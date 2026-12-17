"""Restore verified Taego storehouse sheets as bounded incremental panels."""
from collections import Counter

import numpy as np
import shapely
from shapely.geometry import Polygon
from shapely.ops import unary_union
from engine.normalize import instance_record
from forms import Mesh

BODY = 'SM_Tiger_HS_Storehouse_02'
A = 'SM_Tiger_HS_Storehouse_roof_A'
B = 'SM_Tiger_HS_Storehouse_roof_B'
A_BOUNDS = [-7.96, -4.44, -.19, .09, .03, .18]
B_BOUNDS = [-7.97, -4.57, -.07, .30, .31, .17]
COUNTS = Counter({BODY: 1, A: 4, B: 2})
# Pivot positions and basis scales in the body frame, surveyed from a pure family.
SLOTS = {A: [(-3.29,-.21,.77,1.32), (9.31,-.21,.77,1.32),
             (-3.30,.20,-.79,-1.37), (-9.55,.20,-.79,-1.37)],
         B: [(3.16,-.21,.81,1.32), (3.01,.20,-.81,-1.32)]}


def _relative(body, part):
    t = np.asarray(body['transform'], float)
    p = np.asarray(part['transform'], float)
    matrix = t[:4].reshape(2, 2)
    if not np.isfinite(t).all() or not np.isfinite(p).all():
        raise ValueError('nonfinite transform')
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.005):
        raise ValueError('body scale')
    inverse = np.linalg.inv(matrix)
    return (p[4:] - t[4:]) @ inverse, p[:4].reshape(2, 2) @ inverse


def _slots(body, parts, name):
    remaining = list(SLOTS[name])
    for part in (p for p in parts if p['name'] == name):
        pos, matrix = _relative(body, part)
        if abs(matrix[0, 1]) > .02 or abs(matrix[1, 0]) > .02:
            return False
        candidates = [v for v in remaining if np.allclose(pos, v[:2], atol=.25, rtol=0)
                      and np.allclose(np.diag(matrix), v[2:], atol=.06, rtol=0)]
        if len(candidates) != 1:
            return False
        remaining.remove(candidates[0])
    return not remaining


def matches(slug, parts):
    if slug != 'taego' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        body = next(p for p in parts if p['name'] == BODY)
        return all(_slots(body, parts, name) for name in (A, B))
    except (KeyError, ValueError, TypeError, np.linalg.LinAlgError):
        return False


def collect(snapshot):
    if snapshot.slug != 'taego':
        return
    for tile, job in snapshot.jobs.items():
        rows = dict(job.get('instances', ()))
        for family in job.get('families', ()):
            records = [(uid, rows[uid]) for uid in family]
            if Counter(snapshot.models[row[0]]['name'] for _, row in records) != COUNTS:
                continue
            parts = [instance_record(row, snapshot.models[row[0]], key=uid) for uid, row in records]
            if matches(snapshot.slug, parts):
                yield tile, parts


def _valid(parts):
    body = next(p for p in parts if p['name'] == BODY)
    if not np.allclose(body['local_bounds_m'], [-9.47,-5.84,-3.01,9.47,5.84,7.63], atol=.03):
        return False
    for part in parts:
        if part['name'] == BODY:
            continue
        expected = A_BOUNDS if part['name'] == A else B_BOUNDS
        if not np.allclose(part['local_bounds_m'], expected, atol=.03):
            return False
        if abs(part['origin_height_m'] - body['origin_height_m'] - 7.31) > .1:
            return False
    return True


def _covered(layers, height, bounds):
    low = np.array(bounds[:2]); high = np.array(bounds[2:])
    polys = []
    for name, faces in layers.items():
        if not name.startswith(('roof_', 'slab_', 'deck_', 'wall_')) or not len(faces):
            continue
        y = faces[:, :, 1]
        xy = faces[:, :, (0, 2)]
        lower = height - 3 if name.startswith('roof_') else height - .4
        near = ((y.min(1) >= lower) & (y.max(1) <= height + .8)
                & np.all(xy.max(1) >= low, axis=1) & np.all(xy.min(1) <= high, axis=1))
        polys.extend(poly for face in xy[near] if (poly := Polygon(face)).area > 1e-6)
    return unary_union(polys)


def _supported(poly, part, field):
    # Several interior points must agree with a surface close to the placement.
    box = poly.bounds
    points = [poly.representative_point()]
    for x in (.25, .5, .75):
        for z in (.25, .5, .75):
            p = shapely.Point(box[0]+x*(box[2]-box[0]), box[1]+z*(box[3]-box[1]))
            if poly.contains(p):
                points.append(p)
    h = part['origin_height_m']
    if len(points) < 4:
        return False
    return all(h-2.1 <= field.sample(p.x, p.y, raw=True) <= h+1.0
               and field.sample(p.x, p.y, raw=False) < h-1 for p in points)


def _reference_face(face, context):
    polygon, inverse, origin, height = context
    if face[:, 1].min() < height + 5.4 or face[:, 1].max() > height + 7.9:
        return None
    poly = Polygon(face[:, (0, 2)])
    if poly.area < .05 or not poly.intersects(polygon):
        return None
    if poly.intersection(polygon).area < .85 * poly.area:
        return None
    z = (face[:, (0, 2)] - origin) @ inverse
    expected = np.maximum(5.73, 7.57 - .344 * np.abs(z[:, 1]))
    if np.max(np.abs(face[:, 1] - height - expected)) > .32:
        return None
    return poly, list(zip(z[:, 1], face[:, 1] - height))


def _reference(body, part, layers):
    polygon = Polygon(part['outlines'][0])
    matrix = np.asarray(body['transform'][:4]).reshape(2, 2)
    context = polygon, np.linalg.inv(matrix), np.asarray(body['transform'][4:]), body['origin_height_m']
    points, polygons = [], []
    for name, faces in layers.items():
        if not name.startswith('roof_'):
            continue
        for face in faces:
            hit = _reference_face(face, context)
            if hit:
                polygons.append(hit[0])
                points.extend(hit[1])
    if len(points) < 6 or unary_union(polygons).intersection(polygon).area < polygon.area * .4:
        return None
    points = np.asarray(points)
    if np.ptp(points[:, 0]) < 3:
        return None
    slope, intercept = np.polyfit(points[:, 0], points[:, 1], 1)
    if not .25 < abs(slope) < .45 or not 7.35 < intercept < 7.8:
        return None
    return slope, intercept


def _slope(part, context):
    body, parts, layers, _ = context
    pos, _ = _relative(body, part)
    for sibling in parts:
        if sibling is part or sibling['name'] != A:
            continue
        other, _ = _relative(body, sibling)
        if pos[1] * other[1] > 0:
            return _reference(body, sibling, layers)
    return None


def _faces_for_region(part, region, reference):
    body, slope = reference
    mesh = Mesh(part)
    inverse = np.linalg.inv(mesh.basis[np.ix_([0, 2], [0, 2])])
    body_inverse = np.linalg.inv(np.asarray(body['transform'][:4]).reshape(2, 2))
    for tri in shapely.constrained_delaunay_triangles(region).geoms:
        if tri.area < 1e-5:
            continue
        world = np.asarray(tri.exterior.coords)[:3]
        if tri.exterior.is_ccw:
            world = world[::-1]
        points = (world - mesh.origin[[0, 2]]) @ inverse
        local_z = ((world - body['transform'][4:]) @ body_inverse)[:, 1]
        y = np.clip(slope[0] * local_z + slope[1], 5.73, 7.63)
        y += body['origin_height_m'] - part['origin_height_m']
        mesh.triangle([(x, h, z) for (x, z), h in zip(points, y)], role='roof')
    faces = mesh.faces('roof_0')
    normal = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    return faces[np.linalg.norm(normal, axis=1) > 0]


def _panel(part, context):
    body, _, layers, field = context
    if len(part['outlines']) != 1:
        return None
    poly = Polygon(part['outlines'][0])
    if not poly.is_valid or not 25 < poly.area < 45 or not _supported(poly, part, field):
        return None
    region = poly.difference(_covered(layers, part['origin_height_m'], poly.bounds))
    if region.area < .5:
        return None
    slope = _slope(part, context)
    if slope is None:
        return None
    return _faces_for_region(part, region, (body, slope))


def restore(parts, layers, field):
    if not matches('taego', parts):
        return None
    try:
        if not _valid(parts):
            return None
        body = next(p for p in parts if p['name'] == BODY)
        context = body, parts, layers, field
        faces = [_panel(p, context) for p in parts if p['name'] == A]
        faces = [a for a in faces if a is not None and len(a)]
        return {'roof_0': np.concatenate(faces).astype('<f4')} if faces else None
    except (KeyError, ValueError, TypeError, np.linalg.LinAlgError):
        return None

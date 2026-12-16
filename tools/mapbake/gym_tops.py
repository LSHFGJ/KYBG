"""Restore a missing supported gym roof from its measured body footprint."""
from collections import Counter

import numpy as np
from shapely import constrained_delaunay_triangles, get_parts
from shapely.geometry import LineString, MultiPoint, Point, Polygon
from shapely.ops import unary_union

BODY = 'SM_NE_School_Gym_01'
RIDGE = 'SM_Tiger_School_Gym_Roof_Tiles_03'
NAMES = {BODY: 1, 'SM_NE_BasketballStand': 2,
         'SM_Baltic_ASchool_Gymladder': 4,
         'SM_Tiger_School_Gym_Roof_Tiles_01': 2,
         'SM_Tiger_School_Gym_Roof_Tiles_02': 15, RIDGE: 4}
BOUNDS = (-18.29, -15.7, -3.0, 5.3, 15.7, 11.9)
PEAK_OFFSET = 11.9
SUPPORT_BUFFER = .15


def _placement(parts):
    body = next(p for p in parts if p['name'] == BODY)
    t = np.asarray(body['transform'], dtype=float)
    matrix = t[:4].reshape(2, 2)
    positions = np.asarray([p['transform'][4:] for p in parts], dtype=float)
    return bool(t.shape == (6,) and np.isfinite(positions).all()
                and np.allclose(matrix @ matrix.T, np.eye(2), atol=.003)
                and np.linalg.det(matrix) > .99
                and np.max(np.linalg.norm(positions-t[4:], axis=1)) < 40)


def matches(slug, parts):
    if slug != 'rondo' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    try:
        return _placement(parts)
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _plan(body):
    if not np.allclose(body['local_bounds_m'], BOUNDS, atol=.02, rtol=0):
        return None
    shapes = [Polygon(r).buffer(0) for r in body['outlines'] if len(r) >= 3]
    plan = unary_union(shapes)
    if plan.geom_type != 'Polygon' or not 679 < plan.area < 681 or plan.interiors:
        return None
    return plan


def _top_edges(walls, peak):
    lines = []
    for face in walls:
        for i, j in ((0, 1), (1, 2), (2, 0)):
            if abs(face[i, 1]-peak) < .03 and abs(face[j, 1]-peak) < .03:
                lines.append(LineString([face[i, (0, 2)], face[j, (0, 2)]]))
    return unary_union(lines)


def _supported(plan, walls, peak):
    edges = _top_edges(walls, peak)
    return plan.boundary.intersection(edges.buffer(SUPPORT_BUFFER)).length >= plan.length * .99


def _surface_matches(plan, field, peak):
    x0, z0, x1, z1 = plan.bounds
    points = [Point(x, z) for x in np.linspace(x0, x1, 9)
              for z in np.linspace(z0, z1, 9) if plan.buffer(-1).covers(Point(x, z))]
    if len(points) < 12:
        return False
    x = np.array([p.x for p in points])
    z = np.array([p.y for p in points])
    raw = np.asarray(field.sample(x, z, raw=True))
    return bool(raw.shape == x.shape and np.isfinite(raw).all()
                and np.all(np.abs(raw-peak) < .25))


def _projection(faces):
    shapes = [Polygon(face[:, (0, 2)]) for face in faces]
    return unary_union([shape for shape in shapes if shape.area > 1e-7])


def _has_high_detail(old, plan, peak):
    for name, faces in old.items():
        arr = np.asarray(faces)
        if arr.ndim != 3 or arr.shape[1:] != (3, 3) or not np.isfinite(arr).all():
            return True
        if name.startswith('roof_') and name != 'roof_1':
            if _projection(arr).intersection(plan).area > .01:
                return True
        for face in arr[arr[:, :, 1].max(axis=1) > peak + .05]:
            if MultiPoint(face[:, (0, 2)]).convex_hull.intersects(plan):
                return True
    return False


def _triangles(region, peak):
    result = []
    for tri in get_parts(constrained_delaunay_triangles(region)):
        coords = np.asarray(tri.exterior.coords)[:3]
        result.append(np.column_stack((coords[:, 0], np.full(3, peak), coords[:, 1])))
    faces = np.asarray(result, dtype=np.float32).reshape(-1, 3, 3)
    if not len(faces):
        return faces
    size = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
    return faces[size > 1e-7]


def _valid_arrays(arrays):
    return all(a.ndim == 3 and a.shape[1:] == (3, 3) and np.isfinite(a).all()
               for a in arrays)


def _validated_plan(body, parts, old):
    peak = float(body['origin_height_m']) + PEAK_OFFSET
    ridges = [float(p['origin_height_m']) for p in parts if p['name'] == RIDGE]
    plan = _plan(body)
    if plan is None or not np.isfinite(peak) or not np.allclose(ridges, peak, atol=.03):
        return None
    walls, roof = np.asarray(old['wall_1']), np.asarray(old['roof_1'])
    if not _valid_arrays((walls, roof)):
        return None
    projected = _projection(roof)
    if projected.intersection(plan).area > 10 or not _supported(plan, walls, peak):
        return None
    return plan, peak, projected, roof


def build(parts, old, field):
    if not matches('rondo', parts):
        return None
    try:
        body = next(p for p in parts if p['name'] == BODY)
        geometry = _validated_plan(body, parts, old)
        if geometry is None:
            return None
        plan, peak, projected, roof = geometry
        if _has_high_detail(old, plan, peak):
            return None
        if not _surface_matches(plan, field, peak):
            return None
        added = _triangles(plan.difference(projected.buffer(.02)), peak)
        if not len(added):
            return None
        return {**old, 'roof_1': np.concatenate((roof, added)).astype(np.float32)}
    except (KeyError, TypeError, ValueError, StopIteration, AttributeError):
        return None

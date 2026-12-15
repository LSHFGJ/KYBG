"""Recover only locally level, independently placed Sanhok town roof sheets."""
from collections import defaultdict
from math import floor

import numpy as np
from engine.normalize import instance_record
from shapely import constrained_delaunay_triangles
from shapely.geometry import MultiPoint, Point, Polygon, box, mapping
from shapely.ops import unary_union

from forms import Mesh

NAME = 'SM_DES_Town_Roof_Sheet_03'
PREFIX = 'SM_DES_Town_Roof_Sheet_'
BOUNDS = (-1.32, -.81, -.07, 1.33, .81, .05)
HEIGHT_TOL = .18
NEIGHBOR_TOL = .10
MIN_GAP_AREA = 2.

def matches(slug, parts):
    if slug != 'sanhok' or len(parts) != 1 or parts[0].get('name') != NAME:
        return False
    try:
        transform = np.asarray(parts[0]['transform'], dtype=float)
        return (transform.shape == (6,) and np.isfinite(transform).all()
                and 2.15 < np.linalg.norm(transform[:2]) < 2.75
                and abs(np.linalg.det(transform[:4].reshape(2, 2))) > 1)
    except (KeyError, TypeError, ValueError):
        return False

def _polygon(part):
    shape = Polygon(part['outlines'][0])
    if not shape.is_valid or not 3 < shape.area < 35:
        raise ValueError('unexpected sheet outline')
    return shape

def _valid(part):
    t = np.asarray(part['transform'], dtype=float)
    bounds = np.asarray(part['local_bounds_m'], dtype=float)
    return (part['name'] == NAME and t.shape == (6,) and np.isfinite(t).all()
            and 2.15 < np.linalg.norm(t[:2]) < 2.75
            and bounds.shape == (6,) and np.allclose(bounds, BOUNDS, atol=.02, rtol=0)
            and np.isfinite(part['origin_height_m']) and abs(np.linalg.det(t[:4].reshape(2, 2))) > 1)

def _adjacent(a, b):
    if not _valid(a) or not _valid(b):
        return False
    if abs(a['origin_height_m'] - b['origin_height_m']) > NEIGHBOR_TOL:
        return False
    aa, bb = np.asarray(a['transform'][:2]), np.asarray(b['transform'][:2])
    ratio = np.linalg.norm(aa) / np.linalg.norm(bb)
    alignment = abs(aa @ bb) / (np.linalg.norm(aa) * np.linalg.norm(bb))
    return .85 < ratio < 1.18 and alignment > .90 and _polygon(a).distance(_polygon(b)) < .15

def _parts(job, models):
    rows = dict(job.get('instances', ()))
    singles = {f[0] for f in job.get('families', ()) if len(f) == 1}
    candidates, grid = [], defaultdict(list)
    for uid, row in rows.items():
        model = models[row[0]]
        if not model['name'].startswith(PREFIX):
            continue
        p = instance_record(row, model, key=uid)
        x, z = p['transform'][4:]
        grid[(floor(x / 10), floor(z / 10))].append(p)
        if uid in singles and model['name'] == NAME:
            candidates.append(p)
    return candidates, grid

def _near(part, grid):
    x, z = (floor(v / 10) for v in part['transform'][4:])
    return [p for i in range(x-1, x+2) for j in range(z-1, z+2)
            for p in grid.get((i, j), ()) if p['key'] != part['key']]

def _choose(part, nearby):
    shape = _polygon(part)
    for p in nearby:
        if (abs(p['origin_height_m'] - part['origin_height_m']) > .6
                and shape.intersection(_polygon(p)).area > .2):
            return None
    found = [p for p in nearby if p['name'] == NAME and _adjacent(part, p)]
    return found[0] if len(found) == 1 else None

def _candidate(part, grid):
    try:
        return _choose(part, _near(part, grid))
    except (KeyError, ValueError, TypeError):
        return None

def collect(snapshot):
    if snapshot.slug != 'sanhok':
        return
    for key, job in snapshot.jobs.items():
        candidates, grid = _parts(job, snapshot.models)
        for part in candidates:
            neighbor = _candidate(part, grid)
            if neighbor is not None:
                yield key, [part, neighbor]

def _sample_cell(field, x, z, *, height):
    for dx, dz in ((0, 0), (-.2, -.2), (-.2, .2), (.2, -.2), (.2, .2)):
        raw = float(field.sample(x+dx, z+dz, raw=True))
        ground = float(field.sample(x+dx, z+dz, raw=False))
        if not np.isfinite(raw + ground) or abs(raw-height) > HEIGHT_TOL or height-ground < 2:
            return False
    return True

def _sample_patch(cell, field, height):
    point = cell.representative_point()
    if not _sample_cell(field, point.x, point.y, height=height):
        return False
    pieces = list(cell.geoms) if hasattr(cell, 'geoms') else [cell]
    for piece in pieces:
        if piece.geom_type != 'Polygon':
            return False
        center = piece.representative_point()
        for x, z in piece.exterior.coords:
            x, z = .8*x + .2*center.x, .8*z + .2*center.y
            if not _sample_cell(field, x, z, height=height):
                return False
    return True

def _survey(part, field):
    shape = _polygon(part)
    x0, z0, x1, z1 = shape.bounds
    cells = []
    for x in range(floor(x0), floor(x1)+1):
        for z in range(floor(z0), floor(z1)+1):
            cell = shape.intersection(box(x, z, x+1, z+1))
            if cell.area < .5:
                continue
            if _sample_patch(cell, field, part['origin_height_m']):
                cells.append(cell)
    return unary_union(cells)

def _coverage(shape, layers, height):
    x0, z0, x1, z1 = shape.bounds
    covered = []
    for name, faces in layers.items():
        if not name.startswith(('roof_', 'slab_', 'deck_')) or not len(faces):
            continue
        lo, hi = faces.min(axis=1), faces.max(axis=1)
        mask = ((hi[:, 0] >= x0) & (lo[:, 0] <= x1) & (hi[:, 2] >= z0) &
                (lo[:, 2] <= z1) & (hi[:, 1] >= height-.6) & (lo[:, 1] <= height+.6))
        for triangle in faces[mask]:
            polygon = Polygon(triangle[:, ::2])
            if polygon.is_valid and polygon.area > .001:
                covered.append(polygon)
    return unary_union(covered)

def _faces(part, shape):
    mesh = Mesh(part)
    inverse = np.linalg.inv(mesh.basis)
    height = part['origin_height_m']
    for tri in constrained_delaunay_triangles(shape).geoms:
        points = np.asarray(tri.exterior.coords)[:3]
        world = np.column_stack((points[:, 0], np.full(3, height), points[:, 1]))
        if np.cross(world[1]-world[0], world[2]-world[0])[1] < 0:
            world = world[::-1]
        mesh.triangle((world-mesh.origin) @ inverse, role='roof')
    return mesh.faces('roof_0')

def _connected(shape, neighbor):
    shapes = list(shape.geoms) if hasattr(shape, 'geoms') else [shape]
    target = _polygon(neighbor)
    return unary_union([s for s in shapes if s.geom_type == 'Polygon' and s.distance(target) < .15])

def _near_faces(faces, shape, *, low, high):
    x0, z0, x1, z1 = shape.bounds
    lo, hi = faces.min(axis=1), faces.max(axis=1)
    mask = ((hi[:, 0] >= x0-.2) & (lo[:, 0] <= x1+.2) & (hi[:, 2] >= z0-.2) &
            (lo[:, 2] <= z1+.2) & (hi[:, 1] >= low) & (lo[:, 1] <= high))
    return faces[mask]

def _crosses(face, shape, height):
    y = face[:, 1]
    return (y.min() < height-.15 and y.max() > height+.15
            and shape.intersects(MultiPoint(face[:, ::2]).convex_hull))

def _collision(shape, layers, height):
    for name, faces in layers.items():
        if name == 'Ground' or not len(faces):
            continue
        near = _near_faces(faces, shape, low=height-.15, high=height+.15)
        for face in near:
            if _crosses(face, shape, height):
                return True
    return False

def _support_face(face, shape, field, *, height):
    y = face[:, 1]
    if y.min() > height-1.5 or not height-.15 <= y.max() <= height+.15:
        return False
    cap = MultiPoint(face[y >= height-.15, ::2]).convex_hull
    if shape.distance(cap) > .15:
        return False
    p = cap.centroid
    ground = float(field.sample(p.x, p.y, raw=False))
    if not np.isfinite(ground) or y.min() > ground+.75:
        return False
    foot = MultiPoint(face[y <= ground+.75, ::2]).convex_hull
    return cap.distance(foot) <= .5

def _support(shape, layers, field, *, height):
    for name, faces in layers.items():
        if not name.startswith('wall_') or not len(faces):
            continue
        near = _near_faces(faces, shape, low=height-.15, high=height+.15)
        for face in near:
            if _support_face(face, shape, field, height=height):
                return True
    return False

def _uncovered(part, neighbor, layers, *, field):
    shape = _survey(part, field)
    if shape.is_empty:
        return shape
    shape = shape.difference(_coverage(shape, layers, part['origin_height_m']))
    return _connected(shape, neighbor)

def _sheet_shape(part, neighbor, layers, *, field):
    x, z = neighbor['transform'][4:]
    if not _sample_cell(field, x, z, height=part['origin_height_m']):
        return None
    shape = _uncovered(part, neighbor, layers, field=field)
    return shape if not shape.is_empty and shape.area >= MIN_GAP_AREA else None

def _prepare(parts, layers, field):
    if len(parts) != 2 or not _adjacent(*parts):
        return None
    part, neighbor = parts
    shape = _sheet_shape(part, neighbor, layers, field=field)
    if shape is None:
        return None
    height = part['origin_height_m']
    if _collision(shape, layers, height) or not _support(shape, layers, field, height=height):
        return None
    return part, shape

def restore(parts, layers, field):
    try:
        prepared = _prepare(parts, layers, field)
        if prepared is None:
            return None
        faces = _faces(*prepared)
        cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
        faces = faces[np.linalg.norm(cross, axis=1) > 1e-6]
        return {'roof_0': faces} if len(faces) else None
    except (KeyError, IndexError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

def _pillars(snapshot, parts, shape):
    part, neighbor = parts
    key = part['key'].split('/')[0]
    job = snapshot.jobs[key]
    sizes = {uid: len(fam) for fam in job.get('families', ()) for uid in fam}
    h = part['origin_height_m']
    reference = shape if not shape.is_empty else _polygon(part)
    adjacent = _polygon(neighbor)
    found = []
    for uid, row in job.get('instances', ()):
        model = snapshot.models[row[0]]
        if model['name'] != 'SM_DES_Rural_WallPillar_01' or not h-10 <= row[7] <= h+1:
            continue
        point = Point(row[5:7])
        distance = reference.distance(point)
        if distance > 8:
            continue
        found.append(dict(uid=uid, anchor_m=list(row[5:8]), transform=list(row[1:7]),
                          local_bounds_m=list(model['bbox']), family_size=sizes.get(uid, 0),
                          reference_distance_m=distance, neighbor_distance_m=adjacent.distance(point)))
    return sorted(found, key=lambda p: (p['reference_distance_m'], p['uid']))

def audit(snapshot, parts, layers):
    """Export JSON-ready local evidence; nearby source pillars are not assumed built."""
    try:
        if (snapshot.slug, len(parts)) != ('sanhok', 2) or not _adjacent(*parts):
            return None
        part, neighbor = parts
        field = snapshot.field
        h = part['origin_height_m']
        shape = _uncovered(part, neighbor, layers, field=field)
        x, z = neighbor['transform'][4:]
        level = _sample_cell(field, x, z, height=h)
        support = _support(shape, layers, field, height=h) if not shape.is_empty else False
        collision = _collision(shape, layers, h) if not shape.is_empty else False
        checks = ((shape.area < MIN_GAP_AREA, 'insufficient_uncovered_area'),
                  (not level, 'neighbor_surface_mismatch'), (not support, 'missing_current_support'),
                  (collision, 'existing_collision'))
        reasons = [reason for failed, reason in checks if failed]
        return dict(tile=part['key'].split('/')[0], uid=part['key'], neighbor_uid=neighbor['key'],
                    roof_anchor_m=[*part['transform'][4:], h], patch_area_m2=float(shape.area),
                    patch=mapping(shape) if not shape.is_empty else None, reasons=reasons,
                    distance_reference='uncovered_patch' if not shape.is_empty else 'source_outline',
                    source_pillars=_pillars(snapshot, parts, shape))
    except (KeyError, IndexError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

"""Repair the surveyed Baltic storage roof without replacing unrelated geometry."""
from collections import Counter

import numpy as np
import shapely
from shapely.geometry import Polygon, box
from shapely.ops import unary_union
from forms import Mesh

BODY = 'Baltic_HS_Storage_01'
PREFIX = 'SM_Baltic_HS_Asbestos_Roof_'
BOUNDS = [-2.37, -3.98, -2.62, 2.56, 3.98, 3.12]
# Expected rows in model coordinates: eave distance and ordered positions along it.
ROWS = {
    '02': ((-2.15, [-.15, 2.31]), (2.37, [-3.78, .13])),
    '05': ((-1.97, [-2.11, -.66, 1.82, 3.56]),
           (2.20, [-3.27, -1.07, .64, 2.10])),
    '06': ((-1.96, [-3.57, -2.86, -1.37, .34, 1.04, 2.86]),
           (2.18, [-2.56, -1.85, -.36, 1.35, 2.84, 3.55])),
    '07': ((.09, [-3.94, -.05]),),
}
COUNTS = Counter({BODY: 1, **{PREFIX+k: sum(len(z) for _, z in rows)
                               for k, rows in ROWS.items()}})
RIDGE_X, RIDGE_Y, SLOPE = .05, 3.08, 1.02 / 2.30
POSITION_TOL = .16


def _basis(part):
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return None
    basis = t[:4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.005):
        return None
    return basis if np.linalg.det(basis) > .99 else None


def _orientation(part, basis, spec):
    suffix, side = spec
    transform = np.asarray(part['transform'], dtype=float)
    local = transform[:4].reshape(2, 2) @ basis.T
    expected = np.array([[0, .82], [-.8, 0]]) if suffix == '07' else (
        np.array([[0, -1], [-.906, 0]]) * (-1 if side > 0 else 1))
    return np.allclose(local, expected, atol=.025, rtol=0)


def _row_matches(group, reference, spec):
    basis, origin = reference
    row, suffix = spec
    x, positions = row
    local = [(np.asarray(p['transform'][4:6]) - origin) @ np.linalg.inv(basis) for p in group]
    selected = [(p, v) for p, v in zip(group, local) if abs(v[0] - x) < POSITION_TOL]
    if len(selected) != len(positions):
        return False
    selected.sort(key=lambda item: item[1][1])
    if not np.allclose([v[1] for _, v in selected], positions, atol=POSITION_TOL, rtol=0):
        return False
    return all(_orientation(p, basis, (suffix, x)) for p, _ in selected)


def _matches_rows(parts, body):
    basis = _basis(body)
    if basis is None:
        return False
    origin = np.asarray(body['transform'][4:6])
    for suffix, rows in ROWS.items():
        group = [p for p in parts if p['name'] == PREFIX+suffix]
        if not all(_row_matches(group, (basis, origin), (row, suffix)) for row in rows):
            return False
    return True


def matches(slug, parts):
    if slug != 'erangel' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        body = next(p for p in parts if p['name'] == BODY)
        return _matches_rows(parts, body)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _heights(parts, body):
    origin = body['origin_height_m']
    limits = {'02': (1.92, 2.00), '05': (2.00, 2.10),
              '06': (2.00, 2.10), '07': (3.06, 3.11)}
    return np.isfinite(origin) and all(
        np.isfinite(p['origin_height_m']) and limits[p['name'][-2:]][0] <= p['origin_height_m']-origin <= limits[p['name'][-2:]][1]
        for p in parts if p['name'] != BODY)


def _local_rings(part, facet):
    transform = np.asarray(part['transform'])
    basis = transform[:4].reshape(2, 2)
    return [Polygon((np.asarray(ring)-transform[4:]) @ np.linalg.inv(basis)) for ring in facet['outlines']]


def _valid_planes(planes):
    bounds = [(.05,-3.96,2.34,3.97), (-2.30,-3.97,.15,3.97)]
    if any(not p.is_valid for p in planes):
        return False
    if any(not np.allclose(p.bounds, b, atol=.06) for p, b in zip(planes, bounds)):
        return False
    if not 17.5 < planes[0].area < 18.5 or not 17.5 < planes[1].area < 19.6:
        return False
    return all(p.symmetric_difference(box(*b)).area < limit
               for p, b, limit in zip(planes, bounds, (.35, 1.7)))


def _plane_faces(body, facets):
    rings = [_local_rings(body, facets[i]) for i in (0, 3)]
    if any(len(group) != 1 for group in rings):
        return None
    planes = [group[0] for group in rings]
    return planes if _valid_planes(planes) else None


def _openings(body, facet):
    frames = _local_rings(body, facet)
    if any(not p.is_valid for p in frames) or not frames:
        return None
    holes = [box(.21,-3.34,2.14,-1.25), box(.20,1.17,2.14,3.52)]
    actual = [min(frames, key=lambda p: p.symmetric_difference(h).area) for h in holes]
    if any(p.symmetric_difference(h).area > .2 for p, h in zip(actual, holes)):
        return None
    return actual


def _source_faces(body):
    facets = body['roof_facets']
    if len(facets) != 4 or not np.allclose([f['shade'] for f in facets], [.56,.69,.81,.94], atol=.01):
        return None
    planes = _plane_faces(body, facets)
    holes = _openings(body, facets[2])
    return (planes, holes) if planes is not None and holes is not None else None


def _old_projection(old, mesh):
    faces = [v for k, v in old.items() if k.startswith('roof_') and len(v)]
    if not faces:
        return Polygon()
    points = np.concatenate(faces).astype(float)[:, :, (0, 2)]
    local = (points - mesh.origin[[0, 2]]) @ np.linalg.inv(mesh.basis[np.ix_([0, 2], [0, 2])])
    polygons = [Polygon(tri) for tri in local]
    return unary_union([p for p in polygons if p.is_valid and p.area > 1e-8])


def _add_roof(mesh, source, existing):
    planes, holes = source
    cuts = unary_union([*(h.buffer(.002, join_style='mitre') for h in holes),
                        existing.buffer(.002, join_style='mitre')])
    for side, plane in ((1, planes[0]), (-1, planes[1])):
        region = box(RIDGE_X if side == 1 else -4, -5,
                     4 if side == 1 else RIDGE_X, 5)
        patch = plane.intersection(region).difference(cuts)
        for tri in shapely.constrained_delaunay_triangles(patch).geoms:
            coords = list(tri.exterior.coords)[:3]
            if tri.area < 1e-8:
                continue
            if tri.exterior.is_ccw:
                coords.reverse()
            points = [(x, RIDGE_Y-abs(x-RIDGE_X)*SLOPE, z) for x, z in coords]
            mesh.triangle(points, role='roof')


def _clip_plane(vertices, side):
    def distance(v):
        return RIDGE_Y - side*(v[0]-RIDGE_X)*SLOPE - v[1]
    result = []
    for a, b in zip(vertices, vertices[1:] + vertices[:1]):
        da, db = distance(a), distance(b)
        if da >= 0:
            result.append(a)
        if (da < 0) != (db < 0):
            result.append(a + (b-a) * da / (da-db))
    return result


def _clip_triangle(face):
    vertices = list(face)
    for side in (-1, 1):
        if not vertices:
            break
        vertices = _clip_plane(vertices, side)
    if len(vertices) < 3:
        return []
    return [np.asarray([vertices[0], vertices[i], vertices[i+1]])
            for i in range(1, len(vertices)-1)]


def _wall_safe(local):
    roof = RIDGE_Y - np.abs(local[:, :, 0]-RIDGE_X)*SLOPE
    changed = local[np.any(local[:, :, 1] > roof + 1e-5, axis=1)]
    if not len(changed):
        return True
    top = changed[:, :, 1].max(axis=1)
    bottom = changed[:, :, 1].min(axis=1)
    known_bottom = ((bottom >= -3.70) & (bottom <= -1.50)) | np.isclose(bottom, 3.12, atol=.03)
    inside = ((changed[:, :, 0] >= -2.5) & (changed[:, :, 0] <= 2.65) &
              (changed[:, :, 2] >= -4.1) & (changed[:, :, 2] <= 4.1))
    return bool(np.isclose(top, 3.12, atol=.03).all() and known_bottom.all() and inside.all())


def _trim_walls(old, mesh):
    faces = old.get('wall_0')
    if faces is None or not len(faces):
        return faces
    local = (faces.astype(float) - mesh.origin) @ np.linalg.inv(mesh.basis)
    if not _wall_safe(local):
        return None
    result = []
    for face, original in zip(local, faces):
        roof = RIDGE_Y - np.abs(face[:, 0]-RIDGE_X)*SLOPE
        if np.all(face[:, 1] <= roof + 1e-5):
            result.append(original)
            continue
        for tri in _clip_triangle(face):
            world = mesh.world(tri).astype('<f4')
            if np.linalg.norm(np.cross(world[1]-world[0], world[2]-world[0])) > 1e-7:
                result.append(world)
    return np.asarray(result, dtype='<f4').reshape(-1, 3, 3)


def _build_verified(body, old):
    source = _source_faces(body)
    if source is None:
        return None
    mesh = Mesh(body)
    existing = _old_projection(old, mesh)
    if any(existing.intersection(hole).area > .001 for hole in source[1]):
        return None
    _add_roof(mesh, source, existing)
    result = dict(old)
    added = mesh.faces('roof_0')
    normal = np.cross(added[:,1]-added[:,0], added[:,2]-added[:,0])
    added = added[np.linalg.norm(normal, axis=1) > 0]
    result['roof_0'] = np.concatenate([old.get('roof_0', added[:0]), added]).astype('<f4')
    if 'wall_0' in old:
        result['wall_0'] = _trim_walls(old, mesh)
        if result['wall_0'] is None:
            return None
    return result


def build(parts, old, field):
    if not matches('erangel', parts):
        return None
    try:
        body = next(p for p in parts if p['name'] == BODY)
        if not np.allclose(body['local_bounds_m'], BOUNDS, atol=.03, rtol=0):
            return None
        if not _heights(parts, body):
            return None
        return _build_verified(body, old)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

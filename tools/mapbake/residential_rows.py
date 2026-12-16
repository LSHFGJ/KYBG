"""Recover roofs in reviewed Erangel residential rows and commercial overlaps."""
from collections import Counter

import numpy as np
from engine.roofs import build_roofs
from forms import Mesh

BODY = 'Baltic_Town_Residential_10'
ROOF = BODY + '_Roof'
SHEET1 = 'SM_Baltic_Roof_Sheet_01'
SHEET3 = 'SM_Baltic_Roof_Sheet_03'
COMMERCIAL = ('Baltic_Town_Commercial_06_1F', 'Baltic_Town_Commercial_06_2F',
              'SM_Baltic_Town_Commercial_06_Roof_01')
WOOD = 'Baltic_WoodWall_mdl'
BODY_BOUNDS = [-4.7, -8.34, -4.3, .55, .31, 4.92]
ROOF_BOUNDS = [-4.58, -8.17, 3.79, .48, .18, 4.8]


def _local(part, point):
    t = np.asarray(part['transform'], dtype=float)
    return (np.asarray(point) - t[4:]) @ np.linalg.inv(t[:4].reshape(2, 2))


def _valid_transform(part):
    t = np.asarray(part['transform'], dtype=float)
    return (t.shape == (6,) and np.isfinite(t).all()
            and .98 < abs(np.linalg.det(t[:4].reshape(2, 2))) < 1.02)


def _assignment(parts, bodies):
    assigned = [[] for _ in bodies]
    for part in parts:
        if part['name'] not in (ROOF, SHEET1, SHEET3):
            continue
        index = _assignment_index(part, bodies)
        if index is None:
            return None
        assigned[index].append(part)
    expected = Counter({ROOF: 2, SHEET1: 7, SHEET3: 8})
    return assigned if all(Counter(p['name'] for p in a) == expected for a in assigned) else None


def _assignment_index(part, bodies):
    local = [_local(b, part['transform'][4:]) for b in bodies]
    center = np.zeros(2) if part['name'] == ROOF else np.array([-2.075, -4.015])
    index = int(np.argmin([np.linalg.norm(p - center) for p in local]))
    if part['name'] == ROOF:
        return index if np.linalg.norm(local[index]) <= .03 else None
    x, z = local[index]
    return index if -5.1 < x < .95 and -8.74 < z < .71 else None


def _row_layout(bodies):
    if len(bodies) not in (2, 3):
        return False
    anchor = bodies[0]
    if any(not np.allclose(p['transform'][:4], anchor['transform'][:4], atol=.002) for p in bodies):
        return False
    positions = sorted(_local(anchor, p['transform'][4:])[1] for p in bodies)
    return (all(abs(_local(anchor, p['transform'][4:])[0]) < .12 for p in bodies)
            and all(abs(b - a - 8.14) < .12 for a, b in zip(positions, positions[1:])))


def _mixed_layout(parts, body):
    commercial = [p for p in parts if p['name'] in COMMERCIAL]
    base = commercial[0]['transform']
    if any(not np.allclose(p['transform'], base, atol=.002) for p in commercial):
        return False
    t = np.asarray(body['transform'][:4]).reshape(2, 2)
    other = np.asarray(base[:4]).reshape(2, 2)
    offset = _local(body, base[4:])
    return ((np.allclose(t, -other, atol=.002)
             and np.allclose(offset, [4.65, 5.9], atol=.15))
            or (np.allclose(t, other, atol=.002)
                and np.allclose(offset, [-11.16, -9.37], atol=.15)))


def matches(slug, parts):
    if slug != 'erangel':
        return False
    try:
        return _matches_parts(parts)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _matches_parts(parts):
    bodies = [p for p in parts if p['name'] == BODY]
    wood = [p for p in parts if p['name'] == WOOD]
    kind = _group_kind(parts, bodies, wood)
    if kind is None or not _transforms_valid(parts, bodies):
        return False
    return _group_layout(parts, bodies, wood, kind=kind)


def _transforms_valid(parts, bodies):
    for part in parts:
        transform = np.asarray(part['transform'], dtype=float)
        if transform.shape != (6,) or not np.isfinite(transform).all():
            return False
    return all(_valid_transform(p) for p in bodies)


def _group_layout(parts, bodies, wood, *, kind):
    if kind == 'mixed' and not _mixed_layout(parts, bodies[0]):
        return False
    if wood:
        distances = [np.linalg.norm(_local(b, wood[0]['transform'][4:]) - [-2.075, -4.015])
                     for b in bodies]
        if min(distances) > 5:
            return False
    return bool((kind == 'mixed' or _row_layout(bodies)) and _assignment(parts, bodies) is not None)


def _group_kind(parts, bodies, wood):
    n = len(bodies)
    counts = Counter(p['name'] for p in parts)
    expected = Counter({BODY: n, ROOF: n * 2, SHEET1: n * 7, SHEET3: n * 8})
    if n == 1 and counts == expected + Counter(COMMERCIAL):
        return 'mixed'
    if n in (2, 3) and len(wood) <= 1 and counts == expected + Counter({WOOD: len(wood)}):
        return 'row'
    return None


def _roof_in_bounds(body, faces):
    if not len(faces) or not np.isfinite(faces).all():
        return False
    t = np.asarray(body['transform'])
    local = (faces[:, :, [0, 2]] - t[4:]) @ np.linalg.inv(t[:4].reshape(2, 2))
    lower = [-5.1, -8.8]
    upper = [.9, .7]
    if np.any(local.min(axis=(0, 1)) < lower) or np.any(local.max(axis=(0, 1)) > upper):
        return False
    lo, hi = body['origin_height_m'] + 3.7, body['vertical_bounds_m'][1]
    return bool(faces[:, :, 1].min() >= lo - .1 and faces[:, :, 1].max() <= hi + .02)


def _roof(body, pieces):
    if not np.allclose(body['local_bounds_m'], BODY_BOUNDS, atol=.02):
        return None
    if not _roof_dimensions_match(pieces):
        return None
    points = np.concatenate([np.asarray(r) for p in [body] + pieces for r in p['outlines']])
    low, high = points.min(axis=0) - 1, points.max(axis=0) + 1
    data = {'instances': [body] + pieces, 'bounds_m': [*low, *high]}
    nodes = build_roofs(data, groups=[{'id': 'r10', 'parts': data['instances']}])['nodes']
    if len(nodes) != 1 or nodes[0]['meta']['shape'] != 'flat':
        return None
    solid = nodes[0]['mesh']
    faces = np.asarray(solid.positions)[solid.indices].reshape(-1, 3, 3)
    if not _roof_in_bounds(body, faces):
        return None
    return _mesh_faces(body, faces)


def _roof_dimensions_match(pieces):
    roofs = [p for p in pieces if p['name'] == ROOF]
    return all(np.allclose(p['local_bounds_m'], ROOF_BOUNDS, atol=.02) for p in roofs)


def _mesh_faces(body, faces):
    mesh = Mesh(body)
    inverse = np.linalg.inv(mesh.basis)
    for face in faces:
        if np.linalg.norm(np.cross(face[1] - face[0], face[2] - face[0])) > 1e-5:
            mesh.triangle((face - mesh.origin) @ inverse, role='roof')
    result = mesh.faces('roof_0')
    areas = np.linalg.norm(np.cross(result[:, 1] - result[:, 0], result[:, 2] - result[:, 0]), axis=1)
    return result if len(result) and np.all(areas > 0) else None


def _old_roof_compatible(old, *, mixed):
    roof0 = bool(len(old.get('roof_0', ())))
    if mixed:
        return not roof0
    other_roofs = [v for k, v in old.items() if k.startswith('roof_') and k != 'roof_0']
    return roof0 and not any(len(v) for v in other_roofs)


def _wood_compatible(parts):
    wood = [p for p in parts if p['name'] == WOOD]
    return all(p['kind'] == 'structure' and
               p['vertical_bounds_m'][1] - p['vertical_bounds_m'][0] <= 1.0 for p in wood)


def build(parts, old, field, *, group=None):
    if not matches('erangel', parts) or not old:
        return None
    bodies = [p for p in parts if p['name'] == BODY]
    if not _old_roof_compatible(old, mixed=len(bodies) == 1):
        return None
    try:
        if not _wood_compatible(parts):
            return None
        return _replacement(parts, bodies, old)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None


def _replacement(parts, bodies, old):
    assigned = _assignment(parts, bodies)
    roofs = [_roof(b, a) for b, a in zip(bodies, assigned)]
    if any(r is None for r in roofs):
        return None
    return {**old, 'roof_0': np.concatenate(roofs).astype('<f4')}

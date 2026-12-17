"""Remove the inferred upper floor that crosses the Paramo warehouse hall."""
from collections import Counter
import math

import numpy as np
import volcano_caps

PREFIX = 'SM_Chimera_Local_Warehouse_'
BODY = PREFIX + '01'
ROOF = PREFIX + '01_Roof'
PANEL = PREFIX + '01_Roof_01'
EDGE = PREFIX + '01_Roof_02'
TRIM = PREFIX + '01_Roof_03'
COLUMN = PREFIX + '02_Column_01'
FLOOR = PREFIX + '02_Floor_01'
ROOF2 = PREFIX + '02_Roof_01'
END = PREFIX + '02_Roof_02'
END2 = PREFIX + '02_Roof_03'
WALL = PREFIX + '02_Wall_01'
EXPECTED = {
    BODY: [(0, 0, 1)], ROOF: [(0, 0, 1)],
    PANEL: [(x, 0, 1) for x in range(-24, 0, 3)]
           + [(x, -9, -1) for x in range(-21, 1, 3)],
    EDGE: [(x, 0, 1) for x in (-24, -21, -18, -15, -12, -9, -6, -3.5)],
    TRIM: [(-33.1, -9, -1), (-33.1, -4.45, -1), (-33, 4.55, 1),
           (-33, 9.1, 1), (-32.5, -9, -1), (-32.5, -4.45, -1),
           (-32.4, 4.55, 1), (-32.4, 9.1, 1), (-24.1, -9, -1),
           (-24.1, -4.45, -1), (0, -9, -1), (0, -4.5, -1)],
    COLUMN: [(x, 9, 1) for x in (-28, -23, -18, -13, -8, -3)],
    ROOF2: [(x, 9, 1) for x in (-28, -23, -18, -13, -8, -3)],
    FLOOR: [(0, 9, 1)], END: [(-33, -9, -1)],
    END2: [(0, 9, 1)], WALL: [(0, 0, 1)],
}
# Stay inside the hall walls; the remaining outside slab is left untouched.
INTERIOR = (-23.7, -.3, -8.6, -.4)
TOL = .2
EXTRAS = {'PF_Chimera_Tarp_Local_Wall_01': 1}
SLAB_BOTTOM = 4.75


def _placement(part, origin, inverse):
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        raise ValueError('invalid placement')
    relative = t[:4].reshape(2, 2) @ inverse
    sign = 1 if relative[0, 0] > 0 else -1
    if not np.allclose(relative, np.eye(2) * sign, atol=.012):
        raise ValueError('nonmatching orientation')
    return (*((t[4:] - origin) @ inverse), sign)


def _layout(parts, base):
    t = np.asarray(base['transform'], dtype=float)
    matrix = t[:4].reshape(2, 2)
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.012):
        return False
    inverse = np.linalg.inv(matrix)
    pending = {name: list(points) for name, points in EXPECTED.items()}
    for part in parts:
        x, z, sign = _placement(part, t[4:], inverse)
        points = pending[part['name']]
        candidates = [(math.hypot(x-a, z-b), i) for i, (a, b, s) in enumerate(points) if s == sign]
        if not candidates:
            return False
        distance, index = min(candidates)
        if distance > TOL:
            return False
        points.pop(index)
    return all(not points for points in pending.values())


def _hall_parts(parts):
    hall = [p for p in parts if p.get('name') in EXPECTED]
    extra = [p for p in parts if p.get('name') not in EXPECTED]
    return hall, extra


def matches(slug, parts):
    hall, extra = _hall_parts(parts)
    if slug != 'paramo' or Counter(p.get('name') for p in hall) != Counter({k: len(v) for k, v in EXPECTED.items()}):
        return False
    try:
        base = next(p for p in hall if p['name'] == BODY)
        return _layout(hall, base) and _safe_extras(extra, base)
    except (KeyError, TypeError, ValueError, IndexError, np.linalg.LinAlgError):
        return False


def _safe_extras(parts, base):
    if not parts:
        return True
    counts = Counter(p['name'] for p in parts)
    if len(counts) != 1 or any(EXTRAS.get(k) != v for k, v in counts.items()):
        return False
    ceiling = float(base['origin_height_m']) + SLAB_BOTTOM
    tops = [float(p['origin_height_m']) + float(p['local_bounds_m'][5]) for p in parts]
    return np.isfinite(ceiling) and all(np.isfinite(top) and top < ceiling for top in tops)


def _half(poly, axis, value, *, less):
    result = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        inside_a = a[axis] <= value if less else a[axis] >= value
        inside_b = b[axis] <= value if less else b[axis] >= value
        if inside_a:
            result.append(a)
        if inside_a != inside_b:
            result.append(a + (b - a) * ((value - a[axis]) / (b[axis] - a[axis])))
    return result


def _outside(triangle):
    left, right, bottom, top = INTERIOR
    poly = list(triangle)
    middle = _half(_half(poly, 0, left, less=False), 0, right, less=True)
    return [_half(poly, 0, left, less=True), _half(poly, 0, right, less=False),
            _half(middle, 2, bottom, less=True), _half(middle, 2, top, less=False)]


def _world_faces(poly, basis, offset):
    for i in range(1, len(poly) - 1):
        tri = np.asarray([poly[0], poly[i], poly[i + 1]])
        if np.linalg.norm(np.cross(tri[1] - tri[0], tri[2] - tri[0])) < 1e-7:
            continue
        tri[:, (0, 2)] = tri[:, (0, 2)] @ basis + offset
        yield tri


def _clip_slab(faces, base):
    t = np.asarray(base['transform'], dtype=float)
    basis = t[:4].reshape(2, 2)
    inverse = np.linalg.inv(basis)
    height = base['origin_height_m']
    output = []
    for face in np.asarray(faces, dtype=float):
        if np.any(face[:, 1] < height + SLAB_BOTTOM) or np.any(face[:, 1] > height + 5.02):
            output.append(face)
            continue
        local = face.copy()
        local[:, (0, 2)] = (face[:, (0, 2)] - t[4:]) @ inverse
        for poly in _outside(local):
            output.extend(_world_faces(poly, basis, t[4:]))
    result = np.asarray(output, dtype='<f4').reshape(-1, 3, 3)
    area = np.linalg.norm(np.cross(result[:, 1] - result[:, 0],
                                   result[:, 2] - result[:, 0]), axis=1)
    return result[area > 0]


def _floor_base(parts):
    base = next(p for p in parts if p['name'] == BODY)
    floor = next(p for p in parts if p['name'] == FLOOR)
    if abs(base['origin_height_m'] - floor['origin_height_m']) > .1:
        raise ValueError('warehouse floor elevations differ')
    return base


def build(parts, old, field):
    if not matches('paramo', parts) or not old or 'slab_1' not in old:
        raise ValueError('unsupported warehouse group')
    base = _floor_base(parts)
    slab = _clip_slab(old['slab_1'], base)
    if not len(slab):
        raise ValueError('clipping removed the entire slab')
    wall = next(p for p in parts if p['name'] == WALL)
    return volcano_caps.add_cap(wall, {**old, 'slab_1': slab})

"""Constrain three cargo-generated slabs in the reviewed Deston lumber yards."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import prism

BODY = 'Kiki_BigBoxStore_LumberYard_02'
COIL = 'Heaven_SteelCoil_02'
PLATE = 'Heaven_SteelPlates01'
STACK3 = 'Heaven_SteelStackB03'
STACK4 = 'Heaven_SteelStackB04'
BODY_BOUNDS = [-14.12, -26.77, -3.5, 14.18, 26.77, 12.8]
PROP_BOUNDS = {
    COIL: [-1.89, -.64, -1.87, 1.91, .71, 1.87],
    PLATE: [-1.01, -3.78, 0, 1.01, 4.15, 4.91],
    STACK3: [-1.91, -3.9, 0, 1.91, 3.9, 3.79],
    STACK4: [-1.91, -3.9, 0, 1.91, 3.9, 5.67],
}
PROP_VERTICAL = {name: (bounds[2], bounds[5]) for name, bounds in PROP_BOUNDS.items()}
# Transforms and origins relative to the warehouse, measured from source placements.
LAYOUT = {
    COIL: [((0, 1, -.91, 0), (-4.56, 23.93), 2.62),
           ((0, 1, -1, 0), (-4.44, -14.15), 2.62),
           ((-1, 0, 0, -1), (-2.81, -25.63), 2.62),
           ((-.42, .91, .14, .01), (-11.82, -12.53), 8.64)],
    PLATE: [((-.91, 0, 0, -.77), (-4.21, 13.89), .31),
            ((-.91, 0, 0, -.77), (-4.19, 4.76), .37),
            ((-.91, 0, 0, -.76), (-12.65, -14.23), 4.28),
            ((-.91, 0, 0, -1), (-4.27, -7.66), .37),
            ((-.91, 0, 0, -.76), (-12.65, -5.58), 4.27)],
    STACK3: [((1.5, 0, 0, .73), (-10.99, 13.24), 4.51),
             ((1.56, 0, 0, .73), (-10.82, 7.58), 4.51)],
    STACK4: [((.94, 0, 0, 1), (7.08, z), .5)
             for z in (21.3, 4.43, -4.02, -22.12)],
}
TARGETS = (2.2, 6.21, 8.14)
TOL = .04


def _layout(parts, body):
    t = np.asarray(body['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return False
    matrix = t[:4].reshape(2, 2)
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.003, rtol=0):
        return False
    for name, expected in LAYOUT.items():
        remaining = list(expected)
        for part in (p for p in parts if p['name'] == name):
            if not _consume(part, body, remaining):
                return False
        if remaining:
            return False
    return True


def _consume(part, body, remaining):
    relative = _relative(part, body)
    found = [i for i, (m, xy, h) in enumerate(remaining)
             if np.allclose(relative, (*m, *xy, h), atol=.09, rtol=0)]
    if len(found) != 1:
        return False
    remaining.pop(found[0])
    return True


def _split(parts):
    bodies = [p for p in parts if p['name'] == BODY]
    if len(bodies) not in (1, 2):
        raise ValueError('unexpected warehouse count')
    groups = [[body] for body in bodies]
    _assign_cargo(parts, bodies, groups)
    if any(not _layout(group, group[0]) for group in groups):
        raise ValueError('unexpected cargo arrangement')
    if len(bodies) == 2:
        _check_pair(bodies)
    return groups


def _assign_cargo(parts, bodies, groups):
    for part in parts:
        if part['name'] == BODY:
            continue
        owners = _owners(part, bodies)
        if len(owners) != 1:
            raise ValueError('ambiguous cargo ownership')
        groups[owners[0]].append(part)


def _owners(part, bodies):
    return [i for i, body in enumerate(bodies) if _fits(part, body)]


def _fits(part, body):
    relative = _relative(part, body)
    return any(np.allclose(relative, (*m, *xy, h), atol=.09, rtol=0)
               for m, xy, h in LAYOUT[part['name']])


def _relative(part, body):
    t = np.asarray(body['transform'], dtype=float)
    v = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or v.shape != (6,) or not np.isfinite(v).all():
        raise ValueError('invalid placement')
    inverse = np.linalg.inv(t[:4].reshape(2, 2))
    return np.r_[(v[:4].reshape(2, 2) @ inverse).ravel(),
                 (v[4:]-t[4:]) @ inverse,
                 part['origin_height_m']-body['origin_height_m']]


def _check_pair(bodies):
    a, b = bodies
    ta, tb = np.asarray(a['transform']), np.asarray(b['transform'])
    delta = (tb[4:]-ta[4:]) @ np.linalg.inv(ta[:4].reshape(2, 2))
    if (not np.allclose(ta[:4], tb[:4], atol=.003, rtol=0)
            or abs(delta[0]) > .1 or abs(abs(delta[1])-53.45) > .1
            or abs(a['origin_height_m']-b['origin_height_m']) > .02):
        raise ValueError('unexpected warehouse pair')


def matches(slug, parts):
    try:
        if slug != 'deston':
            return False
        count = sum(p['name'] == BODY for p in parts)
        names = Counter({BODY: count, **{name: len(rows)*count for name, rows in LAYOUT.items()}})
        return count in (1, 2) and Counter(p['name'] for p in parts) == names and bool(_split(parts))
    except (KeyError, TypeError, ValueError, StopIteration, np.linalg.LinAlgError):
        return False


def _outlines(part):
    shapes = [Polygon(ring) for ring in part['outlines']]
    if not shapes or any(not p.is_valid or p.area <= 0 for p in shapes):
        raise ValueError('invalid source outlines')
    return unary_union(shapes)


def _validate_source(parts, body):
    if not np.allclose(body['local_bounds_m'], BODY_BOUNDS, atol=.02, rtol=0):
        raise ValueError('unexpected body bounds')
    origin = body['origin_height_m']
    levels = [s['height_m'] - origin for s in body['sections']]
    if len(levels) != 2 or not np.allclose(sorted(levels), [.5, 4.5], atol=TOL, rtol=0):
        raise ValueError('unexpected body sections')
    for part in parts:
        if part is body:
            continue
        expected = PROP_BOUNDS[part['name']]
        if not np.allclose(part['local_bounds_m'], expected, atol=.02, rtol=0):
            raise ValueError('unexpected cargo bounds')
        heights = np.array(expected)[[2, 5]] + part['origin_height_m']
        if not np.allclose(part['vertical_bounds_m'], heights, atol=.03, rtol=0):
            raise ValueError('unexpected cargo elevations')


def _slab(faces, body_shape, *, count):
    sizes = (140,) if count == 1 else (268, 276)
    if not isinstance(faces, np.ndarray) or faces.shape not in [(n, 3, 3) for n in sizes]:
        raise ValueError('unexpected slab geometry')
    if not np.isfinite(faces).all():
        raise ValueError('nonfinite slab')
    low, top = float(faces[:, :, 1].min()), float(faces[:, :, 1].max())
    if abs(top-low-.22) > TOL:
        raise ValueError('unexpected slab thickness')
    shape = _top_shape(faces, top)
    if not 1500*count-5 < shape.area < 1525*count or shape.symmetric_difference(body_shape).area > 4*count:
        raise ValueError('unexpected slab footprint')
    return low, top, shape


def _top_shape(faces, top):
    triangles = faces[np.all(abs(faces[:, :, 1]-top) < .002, axis=1)]
    polys = [Polygon(t[:, [0, 2]]) for t in triangles]
    return unary_union([p for p in polys if p.is_valid and p.area > .00001])


def _cargo(parts, height):
    shapes = []
    for part in parts:
        if part['name'] == BODY:
            continue
        low, high = part['vertical_bounds_m']
        if low - TOL <= height <= high + TOL:
            shapes.append(_outlines(part))
    if not shapes:
        raise ValueError('no cargo at level')
    return unary_union(shapes)


def _replacements(parts, old, bodies):
    shape = unary_union([_outlines(body) for body in bodies])
    body = bodies[0]
    result, seen = dict(old), set()
    for key, faces in old.items():
        if not key.startswith('slab_'):
            continue
        level = _level(faces, body['origin_height_m'])
        if level is None:
            continue
        if level in seen:
            raise ValueError('ambiguous level')
        seen.add(level)
        result[key] = _trim(parts, faces, shape, count=len(bodies))
    return result if seen else None


def _level(faces, origin):
    if not isinstance(faces, np.ndarray) or not faces.size:
        return None
    if faces.ndim != 3 or faces.shape[1:] != (3, 3) or not np.isfinite(faces).all():
        raise ValueError('invalid slab geometry')
    top = float(np.max(faces[:, :, 1]))
    return next((h for h in TARGETS if abs(top-origin-h) < TOL), None)


def _trim(parts, faces, shape, *, count):
    low, top, slab = _slab(faces, shape, count=count)
    kept = slab.intersection(_cargo(parts, top))
    if not kept.is_valid or kept.is_empty or not .5 < kept.area < 400*count:
        raise ValueError('unexpected retained cargo')
    result = prism(kept, bottom=low, top=top)
    if not len(result) or not np.isfinite(result).all():
        raise ValueError('empty replacement')
    return result


def build(parts, old, field):
    if not matches('deston', parts) or not isinstance(old, dict):
        return None
    try:
        groups = _split(parts)
        for group in groups:
            _validate_source(group, group[0])
        return _replacements(parts, old, [group[0] for group in groups])
    except (KeyError, TypeError, ValueError, IndexError, StopIteration):
        return None

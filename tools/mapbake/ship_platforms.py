"""Trim false floor levels in surveyed Taego shipyard families."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import prism

HALL = 'SM_Tiger_Shipyard_Tiger_Factory_03'
SHIP21 = 'SM_Tiger_Shipyard_Shippart_021'
SHIP31 = 'SM_Tiger_Shipyard_Shippart_031'
SCAFFOLD = 'SM_Tiger_Studio_Scaffolding_01'
ORIGIN = np.array([6122.45, 1562.16])
SCAFFOLDS = ((0, 1, -1, 0, 6121.26, 1580.47),
             (0, -1, 1, 0, 6125.97, 1566.99),
             (0, 1, -1, 0, 6119.27, 1566.99),
             (0, 1, -1, 0, 6119.01, 1543.21),
             (1, 0, 0, 1, 6132.93, 1562.30))
BASE = {HALL: [(0, -1, 1, 0, *ORIGIN)],
        SHIP21: [(-.65, 0, 0, -.65, 6122.45, 1574.22)],
        SHIP31: [(-.75, 0, 0, -1, 6122.45, 1547.87)],
        SCAFFOLD: SCAFFOLDS}
CASES = (((6122.45, 1562.16), ((1, 0), (0, 1))),
         ((6202.32, 1433.61), ((1, 0), (0, 1))),
         ((5848.61, 1417.68), ((0, 1), (-1, 0))),
         ((5848.61, 1548.49), ((0, -1), (1, 0))))
DUAL_CASES = (
    ({HALL: [(0, 1, -1, 0, 5923.99, 1561.98), (0, 1, -1, 0, 5923.96, 1612.13)],
      SHIP21: [(.65, 0, 0, .65, 5923.96, 1600.07)],
      SHIP31: [(.75, 0, 0, 1, 5923.99, 1576.27), (.75, 0, 0, 1, 5923.96, 1626.42)],
      SCAFFOLD: [(-1, 0, 0, -1, 5913.51, 1559.04), (0, -1, 1, 0, 5927.85, 1571.55),
                 (0, -1, 1, 0, 5925.15, 1593.82), (0, 1, -1, 0, 5920.44, 1607.30),
                 (0, -1, 1, 0, 5927.14, 1607.30), (0, -1, 1, 0, 5927.40, 1631.08),
                 (-1, 0, 0, -1, 5913.48, 1611.99)]}, (1076, 2637.59)),
    ({HALL: [(0, -1.02, 1, 0, 6235.34, 1482.90), (0, -1, 1, 0, 6235.34, 1433.18)],
      SHIP21: [(-.65, 0, 0, -.65, 6235.34, 1445.24)],
      SHIP31: [(-.765, 0, 0, -1, 6235.34, 1468.32), (-.75, 0, 0, -1, 6235.34, 1418.89)],
      SCAFFOLD: [(1.02, 0, 0, 1, 6245.82, 1485.90), (0, 1.02, -1, 0, 6231.48, 1473.14),
                 (0, 1, -1, 0, 6234.15, 1451.49), (0, -1, 1, 0, 6238.86, 1438.01),
                 (0, 1, -1, 0, 6232.16, 1438.01), (0, 1, -1, 0, 6231.90, 1414.23),
                 (1, 0, 0, 1, 6245.82, 1433.32)]}, (1012, 2640.78)),
)
TOL = .04


def _transform(row, anchor, rotation):
    matrix = np.asarray(rotation)
    basis = np.asarray(row[:4]).reshape(2, 2) @ matrix
    position = (np.asarray(row[4:]) - ORIGIN) @ matrix + anchor
    return np.r_[basis.ravel(), position]


def _same_rows(actual, rows):
    for target in rows:
        found = next((i for i, row in enumerate(actual)
                      if row.shape == (6,) and np.allclose(row, target, atol=TOL, rtol=0)), None)
        if found is None:
            return False
        actual.pop(found)
    return True


def _same_parts(parts, signature):
    if Counter(p['name'] for p in parts) != Counter({k: len(v) for k, v in signature.items()}):
        return False
    for name, rows in signature.items():
        actual = [np.asarray(p['transform'], dtype=float) for p in parts if p['name'] == name]
        if not _same_rows(actual, rows):
            return False
    return True


def _spec(parts):
    for anchor, rotation in CASES:
        signature = {k: [_transform(row, anchor, rotation) for row in rows]
                     for k, rows in BASE.items()}
        if _same_parts(parts, signature):
            return 540, 1318.95
    for signature, spec in DUAL_CASES:
        if _same_parts(parts, signature):
            return spec
    return None


def matches(slug, parts):
    try:
        return slug == 'taego' and _spec(parts) is not None
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _top_shape(faces, top):
    triangles = faces[np.all(np.abs(faces[:, :, 1] - top) < .002, axis=1)]
    polygons = [Polygon(t[:, (0, 2)]) for t in triangles]
    return unary_union([p for p in polygons if p.is_valid and p.area > 1e-5])


def _outline(part, area, dimensions):
    polygons = [Polygon(ring) for ring in part['outlines']]
    shape = unary_union(polygons)
    if not shape.is_valid or abs(shape.area - area) > .6:
        raise ValueError('unexpected hull outline')
    transform = np.asarray(part['transform'], dtype=float)
    size = np.asarray(dimensions) @ np.abs(transform[:4].reshape(2, 2))
    bounds = np.r_[transform[4:] - size / 2, transform[4:] + size / 2]
    if not np.allclose(shape.bounds, bounds, atol=.08, rtol=0):
        raise ValueError('unexpected hull position')
    return shape


def _slab(old, index, base, *, spec):
    faces = old[f'slab_{index}']
    if not isinstance(faces, np.ndarray) or faces.shape != (spec[0], 3, 3):
        raise ValueError('unexpected slab geometry')
    if not np.isfinite(faces).all():
        raise ValueError('nonfinite slab')
    low, top = float(faces[:, :, 1].min()), float(faces[:, :, 1].max())
    if abs(top - base - (1.75, 3.85)[index - 1]) > TOL or abs(top-low-.22) > TOL:
        raise ValueError('unexpected slab height')
    shape = _top_shape(faces, top)
    if not shape.is_valid or abs(shape.area - spec[1]) > 1:
        raise ValueError('unexpected slab outline')
    return shape, low, top


def _ship_shapes(ships):
    shapes = []
    for part in ships:
        if part['name'] == SHIP21:
            shapes.append(_outline(part, 178.84, (26, 16.28)))
        else:
            transform = np.asarray(part['transform'][:4]).reshape(2, 2)
            area = 147.19 * abs(np.linalg.det(transform)) / .75
            shapes.append(_outline(part, area, (26.52, 7.4)))
    return shapes


def _check_heights(parts, base):
    for part in parts:
        height = float(part['origin_height_m'])
        offset = 1.65 if part['name'] == SHIP31 else 0
        if not np.isfinite(height) or abs(height - base - offset) > TOL:
            raise ValueError('unexpected part height')


def _hulls(parts):
    halls = [p for p in parts if p['name'] == HALL]
    ships = [p for p in parts if p['name'] in (SHIP21, SHIP31)]
    base = float(next(p for p in ships if p['name'] == SHIP21)['origin_height_m'])
    _check_heights(halls + ships, base)
    shapes = _ship_shapes(ships)
    points = np.concatenate([np.asarray(ring) for hall in halls for ring in hall['outlines']])
    return base, unary_union(shapes), np.r_[points.min(axis=0), points.max(axis=0)]


def _trim_slabs(old, result, base, *, footprint, bounds, spec):
    for index in (1, 2):
        shape, low, top = _slab(old, index, base, spec=spec)
        if not np.allclose(shape.bounds, bounds, atol=.08, rtol=0):
            return False
        kept = shape.intersection(footprint)
        if not kept.is_valid or abs(kept.area-footprint.area) > .6:
            return False
        faces = prism(kept, bottom=low, top=top)
        if not len(faces) or not np.isfinite(faces).all():
            return False
        result[f'slab_{index}'] = faces
    return True


def build(parts, old, field):
    if not matches('taego', parts) or not isinstance(old, dict):
        return None
    try:
        base, footprint, bounds = _hulls(parts)
        spec = _spec(parts)
        result = dict(old)
        if not _trim_slabs(old, result, base, footprint=footprint, bounds=bounds, spec=spec):
            return None
        return result
    except (KeyError, TypeError, ValueError, IndexError, StopIteration):
        return None

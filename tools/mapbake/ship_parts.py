"""Trim spurious ship-part floor cuts in the surveyed Taego hall."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import Mesh, prism

HALL = 'SM_Tiger_Shipyard_Tiger_Factory_03'
SHIP = 'SM_Tiger_Shipyard_Shippart_031'
SCAFFOLD = 'SM_Tiger_Studio_Scaffolding_01'
CASES = (
    dict(signature={
        HALL: [(0, 1, -1, 0, 6122.45, 1612.38)],
        SHIP: [(.75, 0, 0, 1, 6122.45, 1626.67)],
        SCAFFOLD: [(-1, 0, 0, -1, 6111.97, 1609.44),
                   (0, -1, 1, 0, 6126.31, 1621.95)],
    }, levels=(4.52, 6.67), hall=(6109.04, 1587.27, 6135.91, 1637.65),
       ship=(6112.505, 1622.97, 6132.395, 1630.37), heights=(4.47, 10.34)),
    dict(signature={
        HALL: [(-1, 0, 0, -1, 5848.61, 1447.72)],
        SHIP: [(0, .75, -1, 0, 5834.32, 1447.72)],
        SCAFFOLD: [(0, -1, 1, 0, 5851.55, 1437.24),
                   (1, 0, 0, 1, 5839.04, 1451.58)],
    }, levels=(4.49, 6.64), hall=(5823.34, 1434.31, 5873.72, 1461.18),
       ship=(5830.62, 1437.775, 5838.02, 1457.665), heights=(4.44, 10.31)),
)
TOL = .025


def _signature(parts, signature):
    for name, expected in signature.items():
        actual = [p['transform'] for p in parts if p['name'] == name]
        actual.sort(key=lambda t: t[4])
        expected = sorted(expected, key=lambda t: t[4])
        if np.asarray(actual).shape != (len(expected), 6):
            return False
        if not np.allclose(actual, expected, atol=TOL, rtol=0):
            return False
    return True


def _case(parts):
    try:
        names = Counter(p['name'] for p in parts)
        for case in CASES:
            expected = Counter({k: len(v) for k, v in case['signature'].items()})
            if names == expected and _signature(parts, case['signature']):
                return case
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    return None


def matches(slug, parts):
    return slug == 'taego' and _case(parts) is not None


def _top_shape(faces, top):
    flat = faces[np.all(np.abs(faces[:, :, 1] - top) < .002, axis=1)]
    shapes = [Polygon(t[:, (0, 2)]) for t in flat]
    return unary_union([p for p in shapes if p.is_valid and p.area > 1e-5])


def _slab(old, level, case):
    faces = old.get(f'slab_{level}')
    if not isinstance(faces, np.ndarray) or faces.shape != (540, 3, 3):
        raise ValueError('unexpected slab')
    if not np.isfinite(faces).all():
        raise ValueError('non-finite slab')
    low, top = float(faces[:, :, 1].min()), float(faces[:, :, 1].max())
    if abs(top - case['levels'][level-1]) > TOL or abs(top-low-.22) > TOL:
        raise ValueError('unexpected height')
    shape = _top_shape(faces, top)
    if abs(shape.area-1318.95) > 1 or not shape.is_valid:
        raise ValueError('unexpected slab outline')
    if not np.allclose(shape.bounds, case['hall'], atol=.04):
        raise ValueError('unexpected slab bounds')
    return low, top, shape


def _ship_shape(parts, case):
    ship = next(p for p in parts if p['name'] == SHIP)
    shape = unary_union([Polygon(r) for r in ship['outlines']])
    if not shape.is_valid or abs(shape.area-147.19) > .5:
        raise ValueError('unexpected ship footprint')
    if not np.allclose(shape.bounds, case['ship'], atol=.04):
        raise ValueError('unexpected ship location')
    if not np.allclose(ship['vertical_bounds_m'], case['heights'], atol=TOL):
        raise ValueError('unexpected ship height')
    return ship, shape


def _trim(shape, footprint, heights):
    kept = shape.intersection(footprint)
    if not kept.is_valid or abs(kept.area-footprint.area) > .5:
        raise ValueError('unexpected footprint overlap')
    low, top = heights
    faces = prism(kept, bottom=low, top=top)
    if not len(faces) or not np.isfinite(faces).all():
        raise ValueError('invalid trimmed slab')
    return faces


def build(parts, old, field, *, group=None):
    case = _case(parts)
    if case is None or not isinstance(old, dict):
        return None
    try:
        ship, footprint = _ship_shape(parts, case)
        slabs = [_slab(old, level, case) for level in (1, 2)]
        mesh = Mesh(ship)
        for level, (low, top, shape) in enumerate(slabs, 1):
            faces = _trim(shape, footprint, (low, top))
            mesh.layers[f'slab_{level}'].append(faces)
        return {**old, **{key: mesh.faces(key) for key in mesh.layers}}
    except (KeyError, TypeError, ValueError, IndexError, StopIteration):
        return None

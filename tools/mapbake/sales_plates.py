"""Limit two accessory-derived storeys in the isolated Rondo sales building."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import prism

BODY = 'SM_NE_DirectSalesPlace_01_L'
STORE = 'SM_NE_StoreOutskirt'
MACHINE = 'SM_NE_EVCarFactory_ConditioningSystem_In'
FLOOR = 'SM_NE_Concrete_Floor_01'
NAMES = Counter({BODY: 1, STORE: 3, MACHINE: 3, FLOOR: 2})
HEIGHT_TOL = .04
PLAN_TOL = .2


def _valid_transform(part):
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return False
    return (abs(np.linalg.det(t[:4].reshape(2, 2))) >= .01
            and np.isfinite(float(part['origin_height_m'])))


def matches(slug, parts):
    if slug != 'rondo' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    try:
        if not all(_valid_transform(p) for p in parts):
            return False
        main = next(p for p in parts if p['name'] == BODY)
        basis = np.asarray(main['transform'][:4]).reshape(2, 2)
        return bool(np.allclose(basis @ basis.T, np.eye(2), atol=.02, rtol=0))
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _outline(part):
    rings = part['outlines']
    if len(rings) != 1:
        raise ValueError('expected one outline')
    poly = Polygon(rings[0])
    if not poly.is_valid or poly.is_empty or poly.interiors:
        raise ValueError('invalid outline')
    return poly


def _sections(part, origin, expected):
    heights = sorted(float(s['height_m']) - origin for s in part['sections'])
    return len(heights) == len(expected) and np.allclose(
        heights, expected, atol=HEIGHT_TOL, rtol=0)


def _accessory_plan(rows, base, *, origin, levels, areas):
    if any(not _sections(p, origin, levels) for p in rows):
        raise ValueError('unexpected accessory levels')
    shapes = [_outline(p) for p in rows]
    if any(not areas[0] < shape.area < areas[1] for shape in shapes):
        raise ValueError('unexpected accessory footprint')
    if any(shape.intersection(base).area < shape.area * .7 for shape in shapes):
        raise ValueError('unexpected accessory position')
    return unary_union(shapes)


def _plans(parts):
    body = next(p for p in parts if p['name'] == BODY)
    origin = float(body['origin_height_m'])
    if not _sections(body, origin, [1.]):
        raise ValueError('unexpected main storeys')
    base = _outline(body)
    if not 650 < base.area < 685:
        raise ValueError('unexpected main footprint')
    plans = _accessory_plans(parts, base, origin)
    if any(not _sections(p, origin, [.5]) for p in parts if p['name'] == STORE):
        raise ValueError('unexpected shop levels')
    return origin, base, plans


def _accessory_plans(parts, base, origin):
    specs = {FLOOR: ([-4.28], (14, 19)), MACHINE: ([-1.73, 2.57], (3, 4.2))}
    plans = {}
    for name, (levels, areas) in specs.items():
        rows = [p for p in parts if p['name'] == name]
        plans[name] = _accessory_plan(rows, base, origin=origin, levels=levels, areas=areas)
    return plans


def _plate(faces):
    values = np.asarray(faces)
    if values.ndim != 3 or values.shape[1:] != (3, 3) or not np.isfinite(values).all():
        raise ValueError('invalid slab')
    low, top = float(values[:, :, 1].min()), float(values[:, :, 1].max())
    if abs(top-low-.22) > .01:
        raise ValueError('unexpected slab thickness')
    triangles = values[np.all(abs(values[:, :, 1]-top) < .002, axis=1)]
    plan = unary_union([Polygon(t[:, (0, 2)]) for t in triangles])
    if plan.is_empty or not plan.is_valid:
        raise ValueError('invalid slab plan')
    return low, top, plan


def _slabs(old, origin, expected):
    found = {}
    for key, faces in old.items():
        if not key.startswith('slab_'):
            continue
        low, top, shape = _plate(faces)
        index = next((i for i, h in enumerate(expected) if abs(top-origin-h) < HEIGHT_TOL), None)
        if index is None or index in found:
            raise ValueError('unexpected slab level')
        found[index] = key, low, top, shape
    if len(found) != len(expected):
        raise ValueError('missing slab')
    return found


def _replacement(plan, slab):
    _, low, top, previous = slab
    retained = plan.intersection(previous)
    if retained.symmetric_difference(plan).area > PLAN_TOL:
        raise ValueError('accessory extends outside slab')
    faces = prism(retained, bottom=low, top=top)
    if not len(faces) or not np.isfinite(faces).all():
        raise ValueError('invalid replacement')
    a, b, c = faces.transpose(1, 0, 2)
    if np.any(np.linalg.norm(np.cross(b-a, c-a), axis=1) == 0):
        raise ValueError('degenerate replacement')
    return faces


def build(parts, old, field):
    if not matches('rondo', parts):
        return None
    try:
        origin, base, plans = _plans(parts)
        slabs = _slabs(old, origin, [-4.28, -1.73, 1.02])
        expected = [unary_union([base, plans[FLOOR]]), base, base]
        if any(slabs[i][3].symmetric_difference(shape).area > PLAN_TOL
               for i, shape in enumerate(expected)):
            return None
        result = dict(old)
        for index, name in enumerate((FLOOR, MACHINE)):
            result[slabs[index][0]] = _replacement(plans[name], slabs[index])
        return result
    except (KeyError, TypeError, ValueError, StopIteration, IndexError):
        return None

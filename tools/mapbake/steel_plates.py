"""Remove a verified steel-stack-induced plate in Deston warehouses."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

BODY = 'SM_Kiki_Warehouse_01'
STACK = 'Heaven_SteelStackB04'
NAMES = {BODY: 1, STACK: 6, 'Heaven_SteelCoil_01': 8,
         'Heaven_SteelCoil_02': 3, 'Heaven_SteelPlates01': 1,
         'Heaven_SteelStack01': 1, 'SM_Forklift': 1}
# Local positions of the reviewed, repeated warehouse prop layout, in metres.
LAYOUT = {
    'Heaven_SteelCoil_02': [(-18.85, -3.41), (-5.9, -1.35), (-1.26, 6.22)],
    'SM_Forklift': [(17.41, -1.63)],
    'Heaven_SteelPlates01': [(24.92, -3.96)],
    STACK: [(-18.68, -.1), (-16.93, -9.06), (-14.45, -3.08),
            (-6.59, -5.48), (8.2, -4.26), (15.15, 4.89)],
    'Heaven_SteelCoil_01': [(-18.11, -3.44), (-8.14, -1.76), (-3.23, 5.91),
                            (-1.29, 4.19), (-1.29, 5.2), (7.77, 5.03),
                            (8.85, 5.06), (23.63, -6.12)],
    'Heaven_SteelStack01': [(-22.81, -9.27)],
}
LAYOUT_TOL = .06
BODY_BOUNDS = [-26, -12.45, -3.5, 28.21, 11.51, 10.75]
STACK_BOUNDS = [-1.91, -3.9, 0, 1.91, 3.9, 5.67]
HEIGHT = 6.19
TOL = .04


def matches(slug, parts):
    if slug != 'deston' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    try:
        if not _valid_transforms(parts):
            return False
        t = next(p['transform'] for p in parts if p['name'] == BODY)
        matrix = np.asarray(t[:4]).reshape(2, 2)
        if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.003, rtol=0):
            return False
        return _layout(parts, t)
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _valid_transforms(parts):
    for part in parts:
        transform = np.asarray(part['transform'], dtype=float)
        if transform.shape != (6,) or not np.isfinite(transform).all():
            return False
    return True


def _layout(parts, body_transform):
    matrix = np.asarray(body_transform[:4]).reshape(2, 2).T
    origin = np.asarray(body_transform[4:])
    for name, expected in LAYOUT.items():
        positions = [np.linalg.solve(matrix, np.asarray(p['transform'][4:])-origin)
                     for p in parts if p['name'] == name]
        for point in expected:
            nearby = [i for i, pos in enumerate(positions)
                      if np.linalg.norm(pos-point) < LAYOUT_TOL]
            if len(nearby) != 1:
                return False
            positions.pop(nearby[0])
    return True


def _at_height(part, height):
    return any(abs(section['height_m'] - height) < TOL for section in part['sections'])


def _shape(part):
    shapes = [Polygon(ring) for ring in part['outlines']]
    if not shapes or any(not shape.is_valid or shape.area <= 0 for shape in shapes):
        raise ValueError('invalid outlines')
    return unary_union(shapes)


def _source(parts):
    body = next(p for p in parts if p['name'] == BODY)
    if not np.allclose(body['local_bounds_m'], BODY_BOUNDS, atol=.01, rtol=0):
        raise ValueError('unexpected body')
    height = body['origin_height_m'] + HEIGHT
    if _at_height(body, height):
        raise ValueError('body section at this height')
    stack = _stack_at_height(parts, height)
    return height, _shape(body), _shape(stack)


def _stack_at_height(parts, height):
    stacks = [p for p in parts if p['name'] == STACK]
    if any(not np.allclose(p['local_bounds_m'], STACK_BOUNDS, atol=.01, rtol=0)
           for p in stacks):
        raise ValueError('unexpected stack')
    same = [p for p in stacks if _at_height(p, height)]
    if len(same) != 1:
        raise ValueError('unexpected stack section')
    return same[0]


def _slab_shape(faces, height):
    if not isinstance(faces, np.ndarray) or faces.shape != (84, 3, 3):
        raise ValueError('unexpected slab')
    if not np.isfinite(faces).all():
        raise ValueError('invalid slab')
    low, high = faces[:, :, 1].min(), faces[:, :, 1].max()
    if abs(high-height) > TOL or abs(high-low-.22) > TOL:
        raise ValueError('unexpected slab height')
    top = faces[np.all(np.abs(faces[:, :, 1]-high) < .003, axis=1)]
    shapes = [Polygon(t[:, (0, 2)]) for t in top]
    return unary_union([shape for shape in shapes if shape.is_valid and shape.area > 0])


def _candidate(old, height, body, *, stack):
    for key, faces in old.items():
        if not key.startswith('slab_'):
            continue
        try:
            slab = _slab_shape(faces, height)
            if not 1080 < slab.area < 1088:
                continue
            if slab.symmetric_difference(body).area > 2:
                continue
            if not 4 < slab.intersection(stack).area < 7:
                continue
            if slab.difference(stack).area < 1000:
                continue
            yield key
        except (TypeError, ValueError):
            continue


def build(parts, old, field):
    if not matches('deston', parts) or not isinstance(old, dict):
        return None
    try:
        height, body, stack = _source(parts)
        keys = list(_candidate(old, height, body, stack=stack))
        if len(keys) != 1:
            return None
        return {key: value for key, value in old.items() if key != keys[0]}
    except (KeyError, TypeError, ValueError, StopIteration):
        return None

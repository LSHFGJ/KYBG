"""Limit a prop-derived plate to the steel stack in reviewed Haven groups."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import Mesh
from tenement_walls import supports

BODY = 'Heaven_Small_01'
STACK = 'Heaven_SteelStackB03'
NAMES = Counter({BODY: 1, 'Heaven_SteelPlates01': 4,
                 'Heaven_SteelStack03': 5, STACK: 4})
EXTRA = 'Heaven_SteelStack01'
MIXED_ANCHOR = (631.09, 608.50)
MIXED_EXTRA = (1, 0, 0, 1, 620.83, 602.54)
PLACEMENTS = {
    (478.79, 734.57): (0, 1, -1, 0),
    (630.84, 533.53): (1, 0, 0, 1), (631.09, 568.94): (1, 0, 0, 1),
    MIXED_ANCHOR: (1, 0, 0, 1), (865.57, 897.08): (0, -1, 1, 0),
    (336.68, 658.37): (-.866, .5, -.5, -.866),
    (355.73, 691.37): (-.866, .5, -.5, -.866),
    (362.6, 583.08): (-.5, -.866, .866, -.5),
    (530.1, 264.69): (0, 1, -1, 0),
    (587.58, 352.53): (-.087, .996, -.996, -.087),
    (771.5, 556.27): (.766, -.643, .643, .766),
    (793.35, 587.48): (.819, -.574, .574, .819),
    (920.06, 701.97): (-.814, .581, -.581, -.814),
    (927.2, 556.76): (-.925, .38, -.38, -.925),
    (358.44, 786.98): (1, 0, 0, 1),
    (617.2, 104.76): (.965, -.261, .261, .965),
    (625.84, 136.75): (.965, -.261, .261, .965),
    (128.28, 351.21): (-.342, .94, -.94, -.342),
    (161.04, 366.23): (.966, .259, -.259, .966),
    (821.59, 306.84): (-.925, .38, -.38, -.925),
    (834.47, 338.17): (-.925, .38, -.38, -.925),
}
TEMPLATE = {
    'Heaven_SteelPlates01': [(-.004, .513, -.513, -.004, 1.92, 13.91),
        (-.003, -.513, .513, -.003, -2.5, 5.58),
        (-.003, -.511, .513, -.003, -2.5, 6.22),
        (-.003, -.505, .462, -.003, -2.5, 6.81)],
    'Heaven_SteelStack03': [(.452, 0, 0, .505, 2.39, -6),
        (.324, 0, 0, .505, 7.84, -.11), (-.454, 0, 0, -.53, 2.42, -6.01),
        (.324, 0, 0, .505, .83, 5.34), (-.002, .324, -.505, -.003, 1.86, 12.65)],
    STACK: [(.511, 0, 0, .59, 7.77, -.1), (.59, 0, 0, .59, .62, 5.35),
            (.003, .59, -.59, .003, -2.85, 4.09),
            (.003, .59, -.59, .003, -2.85, 4.09)],
}
TOL = .035


def _one(parts, name):
    return next(part for part in parts if part['name'] == name)


def _same_placement(parts, name, transform):
    anchor, inverse = transform
    expected = list(TEMPLATE[name])
    for part in parts:
        if part['name'] == name:
            row = np.asarray(part['transform'], dtype=float).copy()
            if row.shape != (6,) or not np.isfinite(row).all():
                return False
            row[:4] = (row[:4].reshape(2, 2) @ inverse).ravel()
            row[4:] = (row[4:] - anchor) @ inverse
            index = next((i for i, item in enumerate(expected)
                          if np.allclose(row, item, atol=TOL, rtol=0)), None)
            if index is None:
                return False
            expected.pop(index)
    return not expected


def _valid_body(t):
    if t.shape != (6,) or not np.isfinite(t).all():
        return False
    basis = t[:4].reshape(2, 2)
    return (np.linalg.det(basis) > 0
            and np.allclose(basis @ basis.T, np.eye(2), atol=.004, rtol=0))


def _reviewed_placement(t):
    return any(np.allclose(t[4:], xy, atol=.01, rtol=0)
               and np.allclose(t[:4], basis, atol=.002, rtol=0)
               for xy, basis in PLACEMENTS.items())


def _valid_mixed(parts, anchor):
    return (np.allclose(anchor, MIXED_ANCHOR, atol=.01, rtol=0)
            and np.allclose(_one(parts, EXTRA)['transform'], MIXED_EXTRA, atol=.01, rtol=0))


def matches(slug, parts):
    if slug != 'haven':
        return False
    try:
        names = Counter(p.get('name') for p in parts)
        if names not in (NAMES, NAMES + Counter({EXTRA: 1})):
            return False
        t = np.asarray(_one(parts, BODY)['transform'], dtype=float)
        if not _valid_body(t) or not _reviewed_placement(t):
            return False
        if names != NAMES and not _valid_mixed(parts, t[4:]):
            return False
        transform = t[4:], np.linalg.inv(t[:4].reshape(2, 2))
        return all(_same_placement(parts, name, transform) for name in TEMPLATE)
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _outline(part):
    polygons = [Polygon(ring) for ring in part['outlines']]
    if len(polygons) != 1 or not polygons[0].is_valid or polygons[0].area <= 0:
        raise ValueError('unexpected outline')
    return polygons[0]


def _plate(old, part):
    faces = old['slab_1']
    if not isinstance(faces, np.ndarray) or faces.shape != (12, 3, 3):
        raise ValueError('unexpected plate')
    if not np.isfinite(faces).all():
        raise ValueError('invalid plate')
    low, top = float(faces[:, :, 1].min()), float(faces[:, :, 1].max())
    if abs(top-low-.22) > .01 or abs(top-part['origin_height_m']-4.41) > .03:
        raise ValueError('unexpected height')
    triangles = faces[np.all(abs(faces[:, :, 1]-top) < .002, axis=1)]
    shape = unary_union([Polygon(t[:, (0, 2)]) for t in triangles])
    if abs(shape.area-575.7) > 1 or shape.symmetric_difference(_outline(part)).area > 1:
        raise ValueError('plate does not cover the reviewed body')
    return low, top


def _stack(parts, top, body):
    hits = [p for p in parts for section in p['sections']
            if abs(section['height_m']-top) < .03]
    if len(hits) != 1 or hits[0]['name'] != STACK:
        raise ValueError('unexpected same-height section')
    shape = _outline(hits[0])
    if not 9.5 < shape.area < 9.9 or shape.difference(body).area > .01:
        raise ValueError('unexpected stack footprint')
    return hits[0]


def build(parts, old, field):
    if not matches('haven', parts):
        return None
    try:
        body = _one(parts, BODY)
        low, top = _plate(old, body)
        stack = _stack(parts, top, _outline(body))
        mesh = Mesh(stack)
        mesh.footprint(stack, top-low, top=top-stack['origin_height_m'], role='slab')
        faces = mesh.faces('slab_0')
        if not len(faces) or not np.isfinite(faces).all():
            return None
        result = {**old, 'slab_1': faces}
        if len(parts) == sum(NAMES.values()):
            posts = supports(body, old, top)
            if posts is not None and 'wall_1' in old:
                result['wall_1'] = np.concatenate((old['wall_1'], posts))
        return result
    except (KeyError, TypeError, ValueError, StopIteration, IndexError):
        return None

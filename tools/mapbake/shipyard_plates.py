"""Trim inferred floor plates inside the two reviewed Taego shipyard halls."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from forms import prism

PREFIX = 'SM_Tiger_Shipyard_Factory_01'
BODY, INSIDE = PREFIX + 'Ext', PREFIX + 'Int'
SIDES = (PREFIX + '_SideFloors', PREFIX + '_SideFloors1')
COMMON = {PREFIX + '_RoofBeam2v': 70, PREFIX + '_WallBeams_Box004': 59,
          PREFIX + '_RoofBeam3v': 26, PREFIX + '_CraneLine': 24,
          PREFIX + '_WallBeams_Object017': 12, PREFIX + '_RoofBeam': 11,
          PREFIX + '_WindowsRoof': 10, PREFIX + '_RoofBeamSupport': 4,
          PREFIX + '_RoofBeam1v': 3, BODY: 1, INSIDE: 1,
          SIDES[0]: 1, SIDES[1]: 1, 'SM_Tiger_Shipyard_Shippart_021': 1}
EXTRAS = (
    {'SM_Tiger_SteelStackB06': 8, 'SM_Tiger_Shipyard_Propeller_01': 7,
     'SM_Tiger_Studio_Scaffolding_01': 6, 'SM_Tiger_SteelPlates_01': 4,
     'SM_Tiger_Forklift1': 3, 'SM_Tiger_Shipyard_Shippart_031': 2},
    {'SM_Tiger_SteelPlates_01': 10, 'SM_Tiger_Studio_Scaffolding_01': 10,
     'SM_Tiger_Shipyard_Shippart_031': 4, 'SM_Tiger_Forklift1': 2,
     'SM_Tiger_Shipyard_Shippart_01': 1},
)
ANCHORS = (5976.54, 6071.46)
TOPS = (5.53, 6.59, 7.88, 9.08, 10.38, 14.18, 15.48, 20.53)
TOL = .035
STAIR_BUFFER = 3.1
STAIR_CENTERS = ((5.955, -.13), (-5.925, -20.07), (-24.26, 39.665),
                 (-23.915, -.13), (-23.865, -20.06), (-5.975, -.13),
                 (5.955, -20.07), (24.4, 39.65), (23.905, .02), (23.895, -20.07))


def _one(parts, name):
    return next(p for p in parts if p['name'] == name)


def matches(slug, parts):
    if slug != 'taego':
        return False
    names = Counter(p.get('name') for p in parts)
    try:
        index = next(i for i, extra in enumerate(EXTRAS)
                     if names == Counter(COMMON) + Counter(extra))
        anchor = ANCHORS[index]
        for name, x, z in ((BODY, anchor, 1587.85), (INSIDE, anchor+.02, 1587.9),
                           (SIDES[0], anchor+28.39, 1574.35),
                           (SIDES[1], anchor-28.36, 1574.35)):
            t = np.asarray(_one(parts, name)['transform'], dtype=float)
            if t.shape != (6,) or not np.allclose(t, [-1, 0, 0, -1, x, z], atol=.04, rtol=0):
                return False
        return all(np.isfinite(np.asarray(p['transform'], dtype=float)).all()
                   and len(p['transform']) == 6 for p in parts)
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _outlines(part):
    shapes = [Polygon(ring) for ring in part['outlines']]
    if not shapes or any(not p.is_valid or p.area <= 0 for p in shapes):
        raise ValueError('invalid source outlines')
    return unary_union(shapes)


def _cut_region(parts):
    body = _one(parts, BODY)
    anchor = body['transform'][4]
    if not np.allclose(body['vertical_bounds_m'], [-1.24, 30.27], atol=TOL):
        raise ValueError('unexpected hall heights')
    sides = [_outlines(_one(parts, name)) for name in SIDES]
    left, right = sorted(sides, key=lambda p: p.centroid.x)
    if not (abs(left.bounds[2] - (anchor-24.87)) < .05
            and abs(right.bounds[0] - (anchor+24.90)) < .05):
        raise ValueError('unexpected platform bounds')
    interior = box(left.bounds[2], 1539.93, right.bounds[0], 1636.17)
    return interior


def _top_shape(faces, top):
    triangles = faces[np.all(np.abs(faces[:, :, 1] - top) < .002, axis=1)]
    shapes = [Polygon(t[:, (0, 2)]) for t in triangles]
    shapes = [p for p in shapes if p.is_valid and p.area > 1e-5]
    if not shapes:
        raise ValueError('missing top surface')
    return unary_union(shapes)


def _slab_height(faces):
    if not isinstance(faces, np.ndarray) or faces.ndim != 3 or faces.shape[1:] != (3, 3):
        raise ValueError('unexpected slab geometry')
    if len(faces) not in (140, 340) or not np.isfinite(faces).all():
        raise ValueError('invalid slab geometry')
    low, top = float(faces[:, :, 1].min()), float(faces[:, :, 1].max())
    if abs(top-low-.22) > TOL:
        raise ValueError('unexpected slab thickness')
    return low, top


def _hole_guard(shape, anchor):
    if shape.geom_type != 'Polygon' or len(shape.interiors) != 10:
        raise ValueError('unexpected stair holes')
    holes = [Polygon(ring) for ring in shape.interiors]
    expected = list(STAIR_CENTERS)
    for hole in holes:
        center = (hole.centroid.x - anchor, hole.centroid.y - 1587.85)
        choices = [i for i, xy in enumerate(expected)
                   if np.linalg.norm(np.subtract(center, xy)) < .4]
        if len(choices) != 1 or abs(hole.area - 19.32) > .1:
            raise ValueError('unexpected stair placement')
        expected.pop(choices[0])
    return unary_union([hole.buffer(STAIR_BUFFER, join_style='mitre') for hole in holes])


def _stair_guard(old, anchor):
    height = 7.88 if abs(anchor - ANCHORS[0]) < .04 else 5.53
    candidates = []
    for key, faces in old.items():
        if not key.startswith('slab_'):
            continue
        try:
            _, top = _slab_height(faces)
            if len(faces) == 340 and abs(top-height) < TOL:
                candidates.append(_top_shape(faces, top))
        except (TypeError, ValueError):
            continue
    if len(candidates) != 1 or abs(candidates[0].area-6266.34) > 1:
        raise ValueError('missing reviewed stair holes')
    return _hole_guard(candidates[0], anchor)


def _slabs(old):
    chosen = {}
    for key, faces in old.items():
        if not key.startswith('slab_'):
            continue
        try:
            low, top = _slab_height(faces)
        except (TypeError, ValueError):
            continue
        level = next((value for value in TOPS if abs(top-value) < TOL), None)
        if level is not None:
            chosen.setdefault(level, []).append((key, faces, low, top))
    return [items[0] for items in chosen.values() if len(items) == 1]


def _trim(faces, heights, cut):
    low, top = heights
    shape = _top_shape(faces, top)
    if len(faces) == 340 and abs(shape.area-6266.34) > 1:
        raise ValueError('unexpected perforated plate')
    if len(faces) == 140 and not 6300 < shape.area < 6600:
        raise ValueError('unexpected plate area')
    kept = shape.difference(cut)
    if not kept.is_valid or kept.is_empty or not 0.1 < kept.area / shape.area < .9:
        raise ValueError('unexpected trimmed plate')
    result = prism(kept, bottom=low, top=top)
    if not len(result) or not np.isfinite(result).all():
        raise ValueError('empty result')
    return result


def build(parts, old, field):
    if not matches('taego', parts) or not isinstance(old, dict):
        return None
    try:
        anchor = _one(parts, BODY)['transform'][4]
        cut = _cut_region(parts).difference(_stair_guard(old, anchor))
    except (KeyError, TypeError, ValueError, IndexError):
        return None
    result = dict(old)
    for key, faces, low, top in _slabs(old):
        try:
            result[key] = _trim(faces, (low, top), cut)
        except (TypeError, ValueError):
            continue
    return result if any(result[key] is not old[key] for key in old) else None

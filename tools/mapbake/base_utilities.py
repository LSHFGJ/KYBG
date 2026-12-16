"""Repair the surveyed utility building's raised roof projection."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import prism

MAIN = 'Baltic_Military_2__UtilitiesExterior_01'
COUNTS = {MAIN: 1, 'Baltic_Military_UtilitiesInteriorColumns_01': 1,
          'Baltic_Military_UtilitiesRamp_01': 1, 'Baltic_Military_UtilitiesRoom_02': 1,
          'Baltic_Military_UtilitiesRoom_03': 1, 'Military_DieselGenerator_01': 1,
          'Military_DieselGenerator_02': 1, 'Military_UtilitiesSmokeStacks_01': 6,
          'SM_Baltic_Gantry_Crane01_01': 2, 'SM_Baltic_Gantry_Crane01_02': 2,
          'SM_Baltic_Gantry_Crane01_03': 2, 'SM_Baltic_Gantry_Crane01_04': 1,
          'SM_Baltic_WaterContainer_02': 60, 'SM_Baltic_monitor_consoles_02': 22}
SMOKE = 'Military_UtilitiesSmokeStacks_01'
ROOMS = {'Baltic_Military_UtilitiesRoom_02': (11.27, 503.26, [18.3, -6.46, -4.1, 35.83, 22.54, 11.05]),
         'Baltic_Military_UtilitiesRoom_03': (11.34, 556.28, [-29.55, -48.87, -4.1, -6.48, -20., 11.12])}
ROOM_BOUNDS = {'Baltic_Military_UtilitiesRoom_02': [4628.67, 6399.92, 4646.2, 6428.92],
               'Baltic_Military_UtilitiesRoom_03': [4670.98, 6442.52, 4694.05, 6471.33]}
ALIGNED = ('Baltic_Military_UtilitiesInteriorColumns_01', 'Baltic_Military_UtilitiesRamp_01',
           'Baltic_Military_UtilitiesRoom_02', 'Baltic_Military_UtilitiesRoom_03')


def matches(slug, parts):
    if slug != 'erangel' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        return _matches_layout(parts)
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _matches_layout(parts):
    main = next(p for p in parts if p['name'] == MAIN)
    anchor = np.asarray(main['transform'], dtype=float)
    if anchor.shape != (6,) or not np.allclose(anchor, [-1, 0, 0, -1, 4664.5, 6422.46], atol=.01, rtol=0):
        return False
    if any(not np.allclose(p['transform'], anchor, atol=.01, rtol=0)
           for p in parts if p['name'] in ALIGNED):
        return False
    if not _matches_smoke(parts, anchor):
        return False
    return _matches_cranes(parts)


def _matches_smoke(parts, anchor):
    smoke = sorted(tuple(np.round(np.asarray(p['transform'], dtype=float), 2))
                   for p in parts if p['name'] == SMOKE)
    expected = sorted((1., 0., 0., 1., anchor[4]+9.1, anchor[5]+z)
                      for z in (-23., -17., -11., -4.99, 1., 7.))
    return np.allclose(smoke, expected, atol=.02, rtol=0)


def _matches_cranes(parts):
    crane = sorted(tuple(p['transform']) for p in parts if p['name'] == 'SM_Baltic_Gantry_Crane01_01')
    return np.allclose(crane, [[-.453, 0, 0, -.602, 4638.76, 6414.69],
                               [.453, 0, 0, .602, 4638.98, 6414.71]], atol=.01, rtol=0)


def _projections(part):
    if not np.allclose(part['local_bounds_m'], [-42.1, -20.4, -4.1, 19., 34.1, 11.18], atol=.02, rtol=0):
        raise ValueError('unexpected source dimensions')
    rings = [Polygon(r) for facet in part['roof_facets'] for r in facet['outlines']]
    selected = sorted((p for p in rings if p.area > 50), key=lambda p: p.area)
    if len(selected) != 3 or not all(p.is_valid for p in selected):
        raise ValueError('unexpected source roof')
    _validate_roof_positions(selected)
    if not np.isclose(part['vertical_bounds_m'][1], 11.41, atol=.02):
        raise ValueError('unexpected source height')
    return unary_union(selected)


def _validate_roof_positions(selected):
    if not np.allclose([p.area for p in selected], [91.2, 131.04, 1981.34], atol=.1):
        raise ValueError('unexpected source roof areas')
    bounds = [[4645.5, 6408.76, 4653.5, 6420.16],
              [4693.6, 6388.76, 4706.2, 6399.16],
              [4653.7, 6388.62, 4693.4, 6442.46]]
    if not np.allclose([p.bounds for p in selected], bounds, atol=.03, rtol=0):
        raise ValueError('unexpected source roof placement')


def _crane_projection(parts):
    names = ('SM_Baltic_Gantry_Crane01_01', 'SM_Baltic_Gantry_Crane01_04')
    high = [p for p in parts if p['name'] in names]
    if len(high) != 3 or any(not 25.50 < p['vertical_bounds_m'][1] < 25.57 for p in high):
        raise ValueError('unexpected crane heights')
    shapes = [max((Polygon(r) for r in p['outlines']), key=lambda x: x.area) for p in high]
    _validate_crane_positions(shapes)
    return unary_union(shapes)


def _validate_crane_positions(shapes):
    if not all(p.is_valid for p in shapes):
        raise ValueError('invalid crane outline')
    if not np.allclose(sorted(p.area for p in shapes), [26.4, 26.4, 35.73], atol=.1):
        raise ValueError('unexpected crane outlines')
    bounds = sorted(p.bounds for p in shapes)
    expected = [[4634.62, 6403.53, 4636.2, 6425.87],
                [4635.96, 6411.55, 4641.82, 6417.83],
                [4641.54, 6403.53, 4643.12, 6425.87]]
    if not np.allclose(bounds, expected, atol=.03, rtol=0):
        raise ValueError('unexpected crane placement')


def _solid(polygon, *, bottom, top):
    faces = prism(polygon, bottom=bottom, top=top)
    area = np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]), axis=1)
    return faces[area > 1e-7]


def _facet_shape(facet):
    shape = Polygon()
    for ring in facet['outlines']:
        shape = shape.symmetric_difference(Polygon(ring).buffer(0))
    return shape


def _room_shape(part):
    height, area, bounds = ROOMS[part['name']]
    if not np.allclose(part['local_bounds_m'], bounds, atol=.02, rtol=0):
        raise ValueError('unexpected room dimensions')
    if not np.isclose(part['vertical_bounds_m'][1], height, atol=.02, rtol=0):
        raise ValueError('unexpected room height')
    shape = unary_union([_facet_shape(facet) for facet in part['roof_facets']])
    if not shape.is_valid or not np.isclose(shape.area, area, atol=.1, rtol=0):
        raise ValueError('unexpected room roof projection')
    if not np.allclose(shape.bounds, ROOM_BOUNDS[part['name']], atol=.03, rtol=0):
        raise ValueError('unexpected room roof placement')
    return shape


def _room_caps(parts, main):
    caps = []
    for part in parts:
        if part['name'] not in ROOMS:
            continue
        top = ROOMS[part['name']][0]
        shape = _room_shape(part).difference(main)
        cap = _solid(shape, bottom=top-.08, top=top)
        if not len(cap):
            raise ValueError('empty room roof')
        caps.append(cap)
    return caps


def _valid_old_roof(roof):
    if roof.shape != (94, 3, 3) or not np.isfinite(roof).all():
        return False
    if not np.allclose(roof.min((0, 1)), [4570.4, 25.24, 6388.36], atol=.08):
        return False
    return np.allclose(roof.max((0, 1)), [4706.6, 25.56, 6471.33], atol=.08)


def _rebuild_roofs(parts, old, roof):
    part = next(p for p in parts if p['name'] == MAIN)
    polygon = _projections(part)
    high = _crane_projection(parts)
    old_top = unary_union([Polygon(t[:, (0, 2)]) for t in roof
                           if np.allclose(t[:, 1], 25.56, atol=.005)])
    if high.difference(old_top.buffer(.01)).area > .1 or high.intersects(polygon):
        return None
    cap = _solid(polygon, bottom=11.33, top=11.41)
    crane_cap = _solid(high.intersection(old_top), bottom=25.24, top=25.56)
    if not len(cap) or not len(crane_cap):
        return None
    result = dict(old)
    result['roof_9'] = crane_cap
    room_caps = _room_caps(parts, polygon)
    result['roof_2'] = np.concatenate((cap, *room_caps)).astype('<f4')
    return result


def build(parts, old, field):
    try:
        if not matches('erangel', parts):
            return None
        # The isolated source group has one shared cap. An existing lower
        # roof may already cover a room or a newly separated structure.
        if {name for name in old if name.startswith('roof_')} != {'roof_9'}:
            return None
        roof = old['roof_9']
        if not _valid_old_roof(roof):
            return None
        return _rebuild_roofs(parts, old, roof)
    except (KeyError, TypeError, ValueError, IndexError):
        return None

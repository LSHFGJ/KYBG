"""Rebuild the surveyed Rondo urban bridge's independent shore attachments."""
from collections import Counter, defaultdict

import numpy as np
from deck_joints import footprint
from shapely.geometry import Polygon

from forms import Mesh, prism
from port_slabs import _engine, _limit_height

RIVER = 'SM_NE_River_Wall_01'
PLATFORM_DEPTH = .2
PLATFORMS = {'SM_NE_Concrete_Floor_02', 'SM_NE_Concrete_Floor_04',
             'SM_VS7_DP_Main_Square_Floor_03'}
STALLS = {'SM_NE_Stall', 'SM_NE_StreetStall_03'}
ROOF = 'SM_NE_Architec_Roof'
POST_WIDTH = .12
POST_OVERLAP = .03
POSITION_TOLERANCE = .5
MATRIX_TOLERANCE = .004
HEIGHT_TOLERANCE = .04
BASE = (.985, .174, -.174, .985)
REVERSE = tuple(-x for x in BASE)
SIDE = (.174, -.985, .985, .174)
OTHER_SIDE = tuple(-x for x in SIDE)
# Count, placement extents, allowed transforms and surveyed vertical bounds.
SPECS = {
    'SM_NE_DownTown_FootBridge_03': (2, (6833.35, 5876.14, 7030.44, 5910.88), (REVERSE,), ((7.15, 10.85),)),
    'SM_NE_DownTown_FootBridge_04': (2, (6844.40, 5878.04, 7041.45, 5912.79), (REVERSE,), ((2.09, 8.64),)),
    RIVER: (23, (6828., 5882.7, 7210.13, 5979.2), (BASE,), ((-15.09, 2.6), (-17.95, -.26))),
    'SM_NE_Stall': (6, (6895.05, 5887.25, 7206.05, 5964.21), (BASE,), ((2.6, 5.2), (-.25, 2.35))),
    ROOF: (1, (6861.95, 5909.01, 6861.95, 5909.01), ((1.28, .226, -.295, 1.674),), ((-1.87, 3.06),)),
    'SM_NE_Concrete_Floor_02': (2, (6862.01, 5905.93, 6870.29, 5908.65), ((1.083, .191, -.191, 1.083), (.788, .139, -.139, .788)), ((-2.73, -.09), (-2.81, -.17))),
    'SM_NE_Escalator_01': (1, (7004.78, 5878.39, 7004.78, 5878.39), (SIDE,), ((-2.51, 4.04),)),
    'SM_NE_Concrete_Floor_04': (4, (6993.42, 5924.53, 7021.6, 5955.8), ((-.197, 1.184, -1.184, -.197), (-.18, 1.085, -1.085, -.18)), ((-5.78, -3.16), (-5.86, -3.24))),
    'SM_NE_StreetStall_03': (6, (6939.42, 5901.17, 7158.35, 5939.72), (BASE, REVERSE), ((2.5, 4.83),)),
    'SM_NE_Stadium_SquareStructure_01': (1, (7215.52, 5981.69, 7215.52, 5981.69), (BASE,), ((-1.2, 3.26),)),
    'SM_NE_Stadium_SquareStructure_02': (1, (7215.52, 5981.69, 7215.52, 5981.69), (BASE,), ((-1.39, 1.51),)),
    'SM_VS7_DP_Main_Square_Floor_03': (4, (7215.52, 5981.69, 7215.52, 5981.69), (BASE, REVERSE, SIDE, OTHER_SIDE), ((-.8, .2),)),
}


def _close_any(value, choices, tolerance):
    return any(np.allclose(value, choice, atol=tolerance, rtol=0) for choice in choices)


def _type_matches(group, spec):
    _, extents, matrices, heights = spec
    transforms = np.asarray([p['transform'] for p in group], dtype=float)
    levels = np.asarray([p['vertical_bounds_m'] for p in group], dtype=float)
    if transforms.shape != (len(group), 6) or levels.shape != (len(group), 2):
        return False
    if not np.isfinite(transforms).all() or not np.isfinite(levels).all():
        return False
    bounds = np.r_[transforms[:, 4:].min(axis=0), transforms[:, 4:].max(axis=0)]
    if not np.allclose(bounds, extents, atol=POSITION_TOLERANCE, rtol=0):
        return False
    for transform, height in zip(transforms, levels):
        if not _close_any(transform[:4], matrices, MATRIX_TOLERANCE):
            return False
        if not _close_any(height, heights, HEIGHT_TOLERANCE):
            return False
    return len({tuple(np.round(row, 2)) for row in transforms}) == len(group)


def _river_alignment(parts):
    groups = defaultdict(list)
    axis = np.array(BASE[:2])
    normal = np.array([-axis[1], axis[0]])
    for part in parts:
        position = np.asarray(part['transform'][4:]) - [6828., 5882.7]
        low = part['vertical_bounds_m'][1] < 1
        if abs(position @ normal - (35. if low else 0.)) > 1:
            return False
        groups[low].append(float(position @ axis))
    if len(groups[False]) != 15 or len(groups[True]) != 8:
        return False
    return all(np.max(np.diff(sorted(values))) < 45 for values in groups.values())


def _stall_alignment(groups):
    axis = np.array(BASE[:2])
    normal = np.array([-axis[1], axis[0]])
    stalls = groups['SM_NE_Stall'] + groups['SM_NE_StreetStall_03']
    for part in stalls:
        position = np.asarray(part['transform'][4:]) - [6828., 5882.7]
        offset = float(position @ normal)
        low_bank = part['vertical_bounds_m'][0] < 0
        minimum, maximum = (26.5, 51.) if low_bank else (-8.5, 16.2)
        if not minimum <= offset <= maximum:
            return False
    return True


def matches(parts):
    try:
        if Counter(p['name'] for p in parts) != Counter({n: s[0] for n, s in SPECS.items()}):
            return False
        groups = {name: [p for p in parts if p['name'] == name] for name in SPECS}
        return (all(_type_matches(groups[name], spec) for name, spec in SPECS.items())
                and _river_alignment(groups[RIVER]) and _stall_alignment(groups))
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _platform(parts, layer):
    faces = []
    for part in parts:
        top = float(part['vertical_bounds_m'][1])
        if not np.isfinite(top):
            raise ValueError('invalid river platform height')
        outlines = [Polygon(ring).buffer(0) for ring in part['outlines']]
        if not outlines:
            raise ValueError('missing river platform')
        shape = max(outlines, key=lambda polygon: polygon.area)
        if shape.is_empty or shape.area < .01:
            raise ValueError('invalid river platform')
        faces.append(prism(shape, bottom=top-PLATFORM_DEPTH, top=top))
    return {layer: np.concatenate(faces)} if faces else {}


def _river_wall(plan, heights, retained):
    bottom, top = heights
    faces = prism(plan, bottom=bottom, top=top)
    if abs(top+.26) > .03 or not plan.intersects(retained):
        return faces
    # The 18 m deep bank still supports the crossing. Only omit the part
    # of the cap covered by the original road at -0.20 m.
    keep = ~np.all(np.abs(faces[:, :, 1]-top) < .001, axis=1)
    exposed = prism(plan.difference(retained), bottom=bottom, top=top)
    cap = exposed[np.all(np.abs(exposed[:, :, 1]-top) < .001, axis=1)]
    return np.concatenate([faces[keep], cap])


def _river(parts, *, existing=None):
    faces = []
    retained = footprint(existing, -.2)
    for part in parts:
        bottom, top = map(float, part['vertical_bounds_m'])
        if not np.isfinite([bottom, top]).all() or top <= bottom:
            raise ValueError('invalid shore height')
        polygons = [Polygon(ring).buffer(0) for ring in part['outlines']]
        if not polygons or max(p.area for p in polygons) < .01:
            raise ValueError('invalid shore footprint')
        plan = max(polygons, key=lambda p: p.area)
        faces.append(_river_wall(plan, (bottom, top), retained))
    return {'deck_0': np.concatenate(faces)} if faces else {}


def _stall(part):
    mesh = Mesh(part)
    x0, z0, low, x1, z1, top = part['local_bounds_m']
    mesh.box((x0, top-PLATFORM_DEPTH, z0), (x1, top, z1), role='roof')
    for x in (x0, x1-POST_WIDTH):
        for z in (z0, z1-POST_WIDTH):
            mesh.box((x, low-POST_OVERLAP, z), (x+POST_WIDTH, top-PLATFORM_DEPTH, z+POST_WIDTH))
    return {name: mesh.faces(name) for name in mesh.layers}


def _attachment(part, field):
    name = part['name']
    if name in PLATFORMS:
        return _platform([part], 'deck_0')
    if name == ROOF:
        return _platform([part], 'roof_0')
    if name in STALLS:
        return _stall(part)
    output = {key: faces for key, faces in _engine([part], field).items()
              if not key.startswith('slab_')}
    return _limit_height(output, part['vertical_bounds_m'])


def _combine(outputs):
    layers = defaultdict(list)
    for output in outputs:
        for name, faces in output.items():
            if len(faces):
                layers[name].append(faces)
    return {name: np.concatenate(items).astype('<f4') for name, items in layers.items()}


def build(parts, field, *, existing=None):
    if field is None or not matches(parts):
        return None
    try:
        river = [part for part in parts if part['name'] == RIVER]
        outputs = [_river(river, existing=existing)]
        for part in parts:
            if part['name'] == RIVER:
                continue
            output = _attachment(part, field)
            if not any(len(faces) for faces in output.values()):
                return None
            outputs.append(output)
        return _combine(outputs)
    except (KeyError, TypeError, ValueError, IndexError):
        return None

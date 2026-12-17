"""Separate the surveyed eastern Taego dock family from its crane."""
from collections import Counter
import math

import numpy as np
from shapely.errors import GEOSException
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union

import dock_frames
import shipyard_quay
from forms import Mesh, prism

BASE = 'SM_Tiger_Dock_Crane_01_Base1'
TOP = 'SM_Tiger_Dock_Crane_01_Top1'
DOCK1 = 'SM_Tiger_Shipyard_Tiger_BigDock01'
DOCK3 = 'SM_Tiger_Shipyard_Tiger_BigDock03'
DOCK2 = 'SM_Tiger_Shipyard_Tiger_Dock02'

# Complete identity of the reviewed 23_5 family, including its neighbouring tile.
SIGNATURE = Counter([
    (BASE, 1., 0., 0., 1., 6106.62, 1424.92),
    (TOP, .9397, .342, -.342, .9397, 6106.62, 1424.92),
    (DOCK1, 1., 0., 0., 1., 6111.01, 1506.85),
    *((DOCK3, 1., 0., 0., 1., 6111.01, z)
      for z in (1372.85, 1413.85, 1454.85, 1495.85)),
    *((DOCK2, -1., 0., 0., -1., x, 1332.6)
      for x in (6110.7, 6122.7, 6134.7, 6146.7, 6158.7, 6170.7, 6182.7)),
])
SECOND = Counter([
    (BASE, -1., 0., 0., -1., 6048.58, 1380.69),
    (BASE, 1., 0., 0., 1., 6000.26, 1453.73),
    (TOP, -.7071, -.7071, .7071, -.7071, 6048.58, 1380.69),
    (TOP, .9962, .0872, -.0872, .9962, 6000.26, 1453.73),
    (DOCK1, 1., 0., 0., 1., 6004.71, 1506.85),
    (DOCK1, -1., 0., 0., -1., 6044.01, 1320.85),
    (DOCK3, -1., 0., 0., -1., 6044.01, 1331.85),
    *((DOCK3, 1., 0., 0., 1., 6004.71, z)
      for z in (1372.85, 1413.85, 1454.85, 1495.85)),
    *((DOCK3, -1., 0., 0., -1., 6044.02, z)
      for z in (1372.85, 1413.85, 1454.85)),
    *((DOCK2, -1., 0., 0., -1., x, 1332.6)
      for x in (6000.3, 6012.3, 6024.3, 6036.3)),
])
BOUNDS = {
    BASE: [-3.08, -7.73, -.04, 3.08, 7.73, 26.11],
    TOP: [-18.12, -3.28, 25.15, 4.94, 3.28, 43.19],
    DOCK1: [-11.05, -11., -27., .15, .15, .1],
    DOCK3: [-9.06, -41.05, -27., .15, 0., .1],
    DOCK2: [-12., 0., -14.32, 0., 6.3, .1],
}
ORIGIN = {BASE: 5.16, TOP: 5.13, DOCK1: 5.22, DOCK3: 5.22, DOCK2: 3.2}
DECK_THICKNESS = .35
SECTION_HEIGHTS = {
    DOCK1: (-21.78, -18.78, -15.78, -12.78, -9.78, -6.78),
    DOCK3: (-.78, 2.92),
}


def matches(slug, parts):
    if slug != 'taego':
        return False
    try:
        entries = []
        for part in parts:
            t = part['transform']
            if len(t) != 6 or not all(math.isfinite(v) for v in t):
                return False
            entries.append((part['name'], *(round(v, 4) for v in t)))
        return Counter(entries) in (SIGNATURE, SECOND)
    except (KeyError, TypeError, ValueError):
        return False


def _valid(parts):
    try:
        for part in parts:
            name = part['name']
            if not np.allclose(part['local_bounds_m'], BOUNDS[name], atol=.01, rtol=0):
                return False
            origin = part['origin_height_m']
            anchor = tuple(part['transform'][4:])
            target = {(6048.58, 1380.69): 5.29, (6000.26, 1453.73): 5.15}.get(
                anchor, ORIGIN[name]) if name in (BASE, TOP) else ORIGIN[name]
            if not math.isfinite(origin) or abs(origin - target) > .01:
                return False
            expected = [origin + BOUNDS[name][2], origin + BOUNDS[name][5]]
            if not np.allclose(part['vertical_bounds_m'], expected, atol=.02, rtol=0):
                return False
            if not part['outlines']:
                return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _decks(parts):
    faces = []
    for part in parts:
        mesh = Mesh(part)
        # The raw height field confirms a continuous deck at each model's top.
        mesh.footprint(part, DECK_THICKNESS, top=.1, role='deck')
        faces.append(mesh.faces('deck_0'))
    return np.concatenate(faces).astype('<f4')


def _section(section):
    lines = [LineString([(a, b), (c, d)]) for a, b, c, d in section['segments']
             if (a, b) != (c, d)]
    polygons = list(polygonize(unary_union(lines)))
    if not polygons:
        raise ValueError('section does not close')
    return unary_union(polygons)


def _dock_outline(part):
    expected = SECTION_HEIGHTS[part['name']]
    if len(part['sections']) != len(expected) or len(part['outlines']) != 1:
        raise ValueError('missing dock sections')
    outline = Polygon(part['outlines'][0])
    if not outline.is_valid or outline.area <= 1:
        raise ValueError('invalid dock outline')
    return outline


def _dock_core(part):
    expected = SECTION_HEIGHTS[part['name']]
    outline = _dock_outline(part)
    core = outline
    for section, height in zip(part['sections'], expected):
        if not math.isfinite(section['height_m']) or abs(section['height_m']-height) > .02:
            raise ValueError('unexpected section height')
        section_shape = _section(section)
        if section_shape.difference(outline).area > .2:
            raise ValueError('section outside outline')
        core = core.intersection(section_shape)
    if core.geom_type != 'Polygon' or core.area < outline.area * .7:
        raise ValueError('inconsistent dock sections')
    low, high = part['vertical_bounds_m']
    return prism(core, bottom=low, top=high-DECK_THICKNESS)


def _dock_walls(parts):
    faces = []
    for part in parts:
        if part['name'] == DOCK2:
            faces.append(shipyard_quay._part_faces(part)['wall_0'])
        else:
            faces.append(_dock_core(part))
    return faces


def _crane_frame(part):
    alias = dock_frames.BASE if part['name'] == BASE else dock_frames.TOP
    return dock_frames._crane({**part, 'name': alias}).faces('wall_0')


def _counterweight(part):
    sections = part['sections']
    if len(sections) != 5:
        raise ValueError('missing crane sections')
    lower, upper = sections[2:4]
    origin = part['origin_height_m']
    if abs(lower['height_m']-origin-27.6) > .02 or abs(upper['height_m']-origin-31.2) > .02:
        raise ValueError('unexpected crane sections')
    core = _section(lower).intersection(_section(upper))
    if core.geom_type != 'Polygon' or not 35 < core.area < 46:
        raise ValueError('unsupported crane body')
    return prism(core, bottom=lower['height_m'], top=upper['height_m'])


def _crane_joint(base, top):
    mesh = Mesh(base)
    y = base['local_bounds_m'][5] - .2
    mesh.beam((-1.05, y, 0), (1.05, y, 0), .3)
    mesh.beam((0, y, -1.05), (0, y, 1.05), .3)
    tip = top['origin_height_m'] + top['local_bounds_m'][2] + 1 - base['origin_height_m']
    mesh.beam((0, y, 0), (0, tip, 0), .3)
    return mesh.faces('wall_0')


def _crane_details(cranes):
    outputs = [_crane_frame(p) for p in cranes]
    for top in (p for p in cranes if p['name'] == TOP):
        outputs.append(_counterweight(top))
        if len(cranes) > 2:
            base = next(p for p in cranes if p['name'] == BASE and
                        p['transform'][4:] == top['transform'][4:])
            outputs.append(_crane_joint(base, top))
    return outputs


def build(parts, old, field):
    if not matches('taego', parts) or not isinstance(old, dict) or not old or not _valid(parts):
        return None
    try:
        cranes = [part for part in parts if part['name'] in (BASE, TOP)]
        docks = [part for part in parts if part['name'] not in (BASE, TOP)]
        walls = _dock_walls(docks) + _crane_details(cranes)
        result = {'deck_0': _decks(docks), 'wall_0': np.concatenate(walls).astype('<f4')}
        for faces in result.values():
            cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
            if not np.isfinite(faces).all() or np.any(np.linalg.norm(cross, axis=1) <= 1e-6):
                return None
        return result
    except (KeyError, TypeError, ValueError, IndexError, GEOSException, StopIteration):
        return None

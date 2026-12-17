"""Rebuild reviewed Taego shipyard quay families from their source sections."""
from collections import Counter
import math

import numpy as np
from shapely.geometry import LineString, Polygon
from shapely.ops import polygonize, unary_union
from shapely.errors import GEOSException

from forms import Mesh

PREFIX = 'SM_Tiger_Shipyard_Tiger_Dock0'
OUTLINES = {
    '1': [(-2, 2), (-2, 8.3), (6.3, 8.3), (6.3, 0), (0, 0), (0, 2)],
    '2': [(0, 0), (-12, 0), (-12, 6.3), (0, 6.3)],
    '3': [(0, -6.27), (0, 0), (2, 0), (2, 2), (8.3, 2), (8.3, -6.3)],
    '4': [(0, 0), (-10, 0), (-10, 6.3), (2.62, 6.29),
          (11.47, -2.56), (7.01, -7.01)],
    '5': [(-6.3, 0), (-6.3, 8.3), (2, 8.3), (2, 2), (0, 2), (0, 0)],
}
COUNTS = {frozenset('1'): (0, 0), frozenset('2'): (2, 10),
          frozenset('3'): (0, 0), frozenset('12'): (1, 13),
          frozenset('23'): (1, 7), frozenset('24'): (5, 7),
          frozenset('35'): (0, 0), frozenset('235'): (6, 6)}
THICKNESS = .22
LOW, HIGH = -11.12, 3.30
SECTION_HEIGHTS = (-11.12, -8.12, -5.12, -2.12, .88)
JOIN_DISTANCE = .2


def _template(part):
    name = part['name']
    kind = name.removeprefix(PREFIX)
    if name != PREFIX + kind or kind not in OUTLINES:
        raise ValueError('unsupported model')
    t = part['transform']
    if len(t) != 6 or not all(math.isfinite(v) for v in t):
        raise ValueError('invalid transform')
    a, b, c, d, east, south = t
    if not (.97 <= math.hypot(a, b) <= 1.03 and .97 <= math.hypot(c, d) <= 1.03):
        raise ValueError('unsupported scale')
    if abs(a*c + b*d) > .02 or a*d-b*c <= 0:
        raise ValueError('unsupported orientation')
    points = [(east+a*x+c*z, south+b*x+d*z) for x, z in OUTLINES[kind]]
    return kind, Polygon(points)


def _connected(shapes):
    seen = {0}
    while True:
        remaining = set(range(len(shapes))) - seen
        nearby = {i for i in remaining if any(shapes[i].distance(shapes[j]) <= JOIN_DISTANCE
                                               for j in seen)}
        if not nearby:
            return not remaining
        seen.update(nearby)


def matches(slug, parts):
    if slug != 'taego' or not 1 <= len(parts) <= 14:
        return False
    try:
        entries = [_template(part) for part in parts]
        counts = Counter(kind for kind, _ in entries)
        limit = COUNTS.get(frozenset(counts))
        if limit is None or not limit[0] <= counts['2'] <= limit[1]:
            return False
        if any(counts[kind] > 1 for kind in '1345'):
            return False
        shapes = [shape for _, shape in entries]
        if any(shapes[i].intersection(shapes[j]).area > 2
               for i in range(len(shapes)) for j in range(i)):
            return False
        return _connected(shapes)
    except (KeyError, TypeError, ValueError):
        return False


def _section_polygon(section, height, shape):
    actual = section['height_m']
    if not math.isfinite(actual) or abs(actual - height) > .02:
        raise ValueError('unsupported section height')
    lines = [LineString([(s[0], s[1]), (s[2], s[3])]) for s in section['segments']]
    poly = max(polygonize(unary_union(lines)), key=lambda item: item.area, default=None)
    if poly is None or not poly.is_valid:
        raise ValueError('missing closed section')
    if poly.area < shape.area * .9 or poly.difference(shape).area > .2:
        raise ValueError('unsupported section shape')
    return poly


def _source_outline(part, expected):
    low, high = part['vertical_bounds_m']
    if not all(math.isfinite(v) for v in (low, high, part['origin_height_m'])):
        raise ValueError('invalid height')
    if abs(low-LOW) > .02 or abs(high-HIGH) > .02:
        raise ValueError('unsupported height')
    outlines = part['outlines']
    if len(outlines) != 1:
        raise ValueError('unsupported outline')
    shape = Polygon(outlines[0])
    if not shape.is_valid or shape.symmetric_difference(expected).area > .1:
        raise ValueError('outline does not match template')
    return shape


def _core(part, expected):
    shape = _source_outline(part, expected)
    sections = part['sections']
    if len(sections) != len(SECTION_HEIGHTS):
        raise ValueError('missing sections')
    core = shape
    for section, height in zip(sections, SECTION_HEIGHTS):
        core = core.intersection(_section_polygon(section, height, shape))
    if core.geom_type != 'Polygon' or core.area < shape.area * .88:
        raise ValueError('inconsistent sections')
    return core


def _part_faces(part):
    _, expected = _template(part)
    core = _core(part, expected)
    mesh = Mesh(part)
    top = part['vertical_bounds_m'][1] - part['origin_height_m']
    mesh.footprint(part, THICKNESS, top=top, role='deck')
    core_part = {'outlines': [list(core.exterior.coords)]}
    mesh.footprint(core_part, HIGH-THICKNESS-LOW, top=top-THICKNESS, role='wall')
    return {name: mesh.faces(name) for name in ('deck_0', 'wall_0')}


def build(parts, old, field):
    if not matches('taego', parts) or not isinstance(old, dict) or not old:
        return None
    try:
        meshes = [_part_faces(part) for part in parts]
        result = {name: np.concatenate([m[name] for m in meshes]).astype('<f4')
                  for name in ('deck_0', 'wall_0')}
        for faces in result.values():
            cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
            if not np.isfinite(faces).all() or np.any(np.linalg.norm(cross, axis=1) <= 1e-6):
                return None
        return result
    except (KeyError, TypeError, ValueError, IndexError, GEOSException):
        return None

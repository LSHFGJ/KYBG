"""Bridge decks and supports for the two surveyed outer castle crossings."""
import numpy as np
from shapely.geometry import MultiPoint

from castle_spans import deck
from forms import Mesh, prism

DECK_OFFSET = .84
DECK_THICKNESS = .60
PIER_CUT = -5.90
RAIL_TOP = 2.85
RAIL_INNER = 8.82
RAIL_OUTER = 9.72
TOWER_END = 3.1
BOUNDS = {
    'A01': [16.35, -12.06, -23.6, 45.05, 12.06, 2.85],
    'A02': [-16.35, -14.39, -23.6, 16.35, 14.39, 2.85],
}


def _bridge_parts(parts):
    bridge = [p for p in parts if p['name'].endswith(('A01', 'A02'))]
    if len(bridge) != 3:
        raise ValueError('unexpected bridge members')
    for part in bridge:
        suffix = part['name'][-3:]
        if not np.allclose(part['local_bounds_m'], BOUNDS[suffix], atol=.03, rtol=0):
            raise ValueError('unexpected bridge bounds')
    return bridge


def _pier(part, field):
    height = part['origin_height_m']
    section = next(c for c in part['sections'] if abs(c['height_m']-height-PIER_CUT) < .03)
    points = np.asarray(section['segments'], dtype=float).reshape(-1, 2)
    plan = MultiPoint(points).convex_hull.simplify(.08)
    if not 220. < plan.area < 450.:
        raise ValueError('unexpected support section')
    samples = list(plan.exterior.coords) + [plan.centroid.coords[0]]
    ground = np.array([field.sample(e, s, raw=False) for e, s in samples])
    top = height + DECK_OFFSET - DECK_THICKNESS
    if not np.isfinite(ground).all() or ground.min() < height-12. or ground.max() > top+.6:
        raise ValueError('ambiguous support terrain')
    if ground.min() >= top:
        raise ValueError('support above deck')
    faces = prism(plan, bottom=float(ground.min())-.2, top=top)
    return faces[~np.all(np.isclose(faces[:, :, 1], top, atol=.001), axis=1)]


def _rail(part):
    mesh = Mesh(part)
    start, _, _, end, _, _ = part['local_bounds_m']
    segments = [(start, end)]
    if part['name'].endswith('A02'):
        segments = [(start, -TOWER_END), (TOWER_END, end)]
    for lo, hi in segments:
        for side in (-1, 1):
            left, right = sorted((side*RAIL_INNER, side*RAIL_OUTER))
            mesh.box((lo, DECK_OFFSET, left), (hi, RAIL_TOP, right))
    return mesh.faces('wall_0')


def geometry(parts, field):
    bridge = _bridge_parts(parts)
    walls = [_pier(part, field) for part in bridge]
    walls.extend(_rail(part) for part in bridge)
    height = bridge[0]['origin_height_m'] + DECK_OFFSET
    return {'deck_0': deck(bridge, field, elevation=height), 'wall_0': np.concatenate(walls)}

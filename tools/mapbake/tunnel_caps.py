"""Remove a group-wide cap raised above a Karakin underground tunnel."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import Mesh, prism

BUNKER = 'SM_Summerland_Bunker_Small_01'
SHAFT = BUNKER + '_Shaft'
TUNNEL = 'Summerland_Tunnel_01A'
BRANCH = 'SM_Summerland_Tunnel_04'
END = 'SM_Summerland_Tunnel_06'
COUNTS = {BUNKER: 1, SHAFT: 1, TUNNEL: 3, BRANCH: 1, END: 1}
ANCHORS = {BUNKER: (490.47, 685.94, 16.98),
           SHAFT: (490.47, 685.94, 16.98),
           BRANCH: (490.52, 722.12, 7.85),
           END: (490.38, 756.23, 7.97)}
TUNNEL_POSITIONS = ((490.44, 696.91, 7.87), (490.44, 711.12, 7.89),
                    (490.46, 733.04, 7.95))
BOTTOM, TOP = 21.93, 22.25
TOLERANCE = .05
PROTECT_M = .25


def _position(part):
    return (*part['transform'][4:6], part['origin_height_m'])


def _anchors_match(parts):
    for name, expected in ANCHORS.items():
        part, = (p for p in parts if p['name'] == name)
        if not np.allclose(_position(part), expected, atol=TOLERANCE, rtol=0):
            return False
    return True


def matches(slug, parts):
    if slug != 'karakin' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        if any(not np.allclose(p['transform'][:4], (1, 0, 0, 1),
                               atol=.002, rtol=0) for p in parts):
            return False
        if not _anchors_match(parts):
            return False
        actual = sorted(_position(p) for p in parts if p['name'] == TUNNEL)
        return bool(np.allclose(actual, sorted(TUNNEL_POSITIONS), atol=TOLERANCE, rtol=0))
    except (KeyError, TypeError, ValueError):
        return False


def _footprint(part):
    return unary_union([Polygon(ring).buffer(0) for ring in part['outlines']])


def _plan(cap):
    if cap.shape != (94, 3, 3) or not np.isfinite(cap).all():
        return None
    y = cap[:, :, 1]
    if not np.all((abs(y - BOTTOM) < .02) | (abs(y - TOP) < .02)):
        return None
    top = cap[np.all(abs(y - TOP) < .02, axis=1)]
    plan = unary_union([Polygon(face[:, (0, 2)]) for face in top])
    if not 1157 < plan.area < 1161:
        return None
    if not np.allclose(plan.bounds, (474.06, 680.36, 506.68, 765.42), atol=.08):
        return None
    return plan


def _source_mask(parts, plan):
    bunker = next(p for p in parts if p['name'] == BUNKER)
    if not np.allclose(bunker['vertical_bounds_m'], (17.04, 22.23), atol=.04):
        return None
    tunnels = [p for p in parts if p['name'] in (TUNNEL, BRANCH, END)]
    if any(not 11.25 < p['vertical_bounds_m'][1] < 11.75 for p in tunnels):
        return None
    protected = _footprint(bunker).buffer(PROTECT_M)
    mask = unary_union([_footprint(p) for p in tunnels]).difference(protected)
    if not 1050 < plan.intersection(mask).area < 1100:
        return None
    return mask


def build(parts, old, field):
    if not matches('karakin', parts) or 'roof_0' not in old:
        return None
    try:
        plan = _plan(np.asarray(old['roof_0']))
        if plan is None:
            return None
        mask = _source_mask(parts, plan)
        if mask is None:
            return None
        mesh = Mesh({'transform': [1, 0, 0, 1, 0, 0], 'origin_height_m': 0})
        mesh.layers['roof_0'].append(prism(plan.difference(mask), bottom=BOTTOM, top=TOP))
        cap = mesh.faces('roof_0')
        return {**old, 'roof_0': cap} if len(cap) and np.isfinite(cap).all() else None
    except (KeyError, TypeError, ValueError, IndexError):
        return None

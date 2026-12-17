"""Identity checks for the reviewed Erangel port families."""
from collections import Counter
import math

DOCK = 'modularRoad_dock_'
CRANE = {'SM_Baltic_Crane_01_Base', 'SM_Baltic_Crane_01_Top'}
MAIN = Counter({'Baltic_Street_light_a': 4, 'ConcreteDolo_06': 2,
    'SM_Baltic_Crane_01_Base': 1, 'SM_Baltic_Crane_01_Top': 1,
    'SM_Baltic_HS_Substation': 1, 'SM_Baltic_MetalDeck': 2,
    'SM_Tiger_Forklift1': 1, 'modularRoad_dock_01b': 10,
    'modularRoad_dock_02': 205, 'modularRoad_dock_03': 7,
    'modularRoad_dock_03b': 7, 'modularRoad_dock_04': 1,
    'modularRoad_dock_05': 2, 'modularRoad_dock_05d': 6,
    'modularRoad_dock_06': 1, 'modularRoad_dock_07': 26,
    'modularRoad_wall_02': 16, 'modularRoad_wall_04': 23})
WAREHOUSE = Counter({'SM_Baltic_HS_Warehouse_02': 2,
    'SM_Baltic_HS_Warehouse_02_Platform_01': 2,
    'SM_Baltic_Roof_Sheet_01': 50, 'SM_Baltic_Roof_Sheet_02': 32,
    'SM_Baltic_Roof_Sheet_03': 42, 'modularRoad_dock_01b': 4,
    'modularRoad_dock_02': 39, 'modularRoad_dock_07': 19,
    'modularRoad_wall_02': 12, 'modularRoad_wall_04': 24})
EAST_PORT = Counter({'SM_Baltic_Ex_Levee_01': 42, 'modularRoad_dock_02': 41,
    'SM_Baltic_Roof_Sheet_03': 32, 'SM_Baltic_Ex_Levee_02': 7,
    'modularRoad_dock_01': 5, 'modularRoad_dock_01b': 3,
    'modularRoad_dock_07': 3, 'modularRoad_dock_03': 2,
    'modularRoad_dock_03b': 2, 'modularRoad_wall_02': 1,
    'Baltic_HS_Tower': 1, 'DO_SM_Dock_Crane_Base': 1,
    'SM_Baltic_Crane_01_Base': 1, 'SM_Baltic_Crane_01_Top': 1,
    'SM_Tiger_Dock_Crane_01_Top1': 1})
EAST_CRANES = {'SM_Baltic_Crane_01_Base': 'SM_Crane_Tower',
    'SM_Baltic_Crane_01_Top': 'SM_Crane_Arm',
    'DO_SM_Dock_Crane_Base': 'SM_Crane_Tower',
    'SM_Tiger_Dock_Crane_01_Top1': 'SM_Tiger_Dock_Crane_01_Top1'}
NORTH_PORT = Counter({'modularRoad_dock_02': 22, 'SM_Baltic_Ex_Levee_02': 14,
    'SM_Baltic_HS_Dock_B': 4, 'SM_Baltic_HS_Warehouse_04_Floor': 3,
    'Baltic_SM_Walkway_Elevated6m': 2, 'SM_Baltic_HS_Warehouse_04': 2,
    'SM_Baltic_Ex_Tower_01': 1, 'SM_Baltic_Marina_Ground02': 1})
WEST_PORT = Counter({'SM_Baltic_Roof_Sheet_03': 42, 'SM_Baltic_Roof_Sheet_01': 18,
    'modularRoad_wall_02': 13, 'SM_Baltic_Ex_Levee_02': 10,
    'SM_Baltic_HS_Dock_B': 10, 'modularRoad_wall_04': 6,
    'SM_Baltic_Ex_Levee_03': 4, 'SM_Baltic_Marina_Ground02': 4,
    'SM_BaltIc_Prison_OutWall03': 4, 'SM_BaltIc_Prison_OutWall04': 4,
    'modularRoad_dock_02': 4, 'SM_Baltic_Marina_Ground01': 3,
    'SM_Baltic_HS_GuardPost_01': 2, 'modularRoad_dock_01b': 2,
    'modularRoad_dock_03': 1})


SITES = (
    (EAST_PORT, (6180, 5880, 6360, 6150), ('Baltic_HS_Tower', (6208.27, 5915.77))),
    (NORTH_PORT, (4660, 4920, 4710, 4975), ('SM_Baltic_HS_Warehouse_04', (4684.59, 4927.85))),
    (WEST_PORT, (2830, 5740, 2915, 5800), ('modularRoad_dock_03', (2865.59, 5786.01))),
)

def _valid(part):
    t = part.get('transform', ())
    if len(t) != 6 or not all(math.isfinite(v) for v in t):
        return False
    a, b, c, d, east, south = t
    return (4100 < east < 4480 and 7320 < south < 7500 and
            abs(a*d-b*c) > .1)

def _site_transform(part, limits):
    t = part['transform']
    if len(t) != 6 or not all(math.isfinite(v) for v in t):
        return False
    x0, z0, x1, z1 = limits
    return (abs(t[0]*t[3]-t[1]*t[2]) >= 1e-6 and
            x0 < t[4] < x1 and z0 < t[5] < z1)

def _site_match(parts, limits, *, anchor):
    try:
        if not all(_site_transform(part, limits) for part in parts):
            return False
        name, position = anchor
        anchors = [p for p in parts if p['name'] == name]
        return bool(anchors) and all(math.dist(p['transform'][4:], position) < .1
                                     for p in anchors)
    except (KeyError, TypeError, ValueError):
        return False

def _legacy_match(names, parts):
    if not all(_valid(p) for p in parts):
        return False
    if names == MAIN:
        pivots = [p['transform'][4:] for p in parts if p['name'] in CRANE]
        return all(math.dist(p, (4408.51, 7417.81)) < .2 for p in pivots)
    if names == WAREHOUSE:
        return _warehouse_match(parts)
    return False

def _warehouse_match(parts):
    pivots = [p['transform'][4:] for p in parts
              if p['name'] == 'SM_Baltic_HS_Warehouse_02']
    return all(any(math.dist(p, q) < .2 for p in pivots)
               for q in ((4204.03, 7373.76), (4252.26, 7372.33)))

def matches(slug, parts):
    if slug != 'erangel':
        return False
    names = Counter(p.get('name') for p in parts)
    for counts, limits, anchor in SITES:
        if names == counts:
            return _site_match(parts, limits, anchor=anchor)
    return _legacy_match(names, parts)

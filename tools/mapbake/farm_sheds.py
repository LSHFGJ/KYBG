"""Restore the reviewed Rondo warehouse and its adjacent roof panel."""
from collections import Counter

import numpy as np

from forms import Mesh

BODY = 'SM_NE_HS_Warehouse_02_S'
ROOF = 'SM_NE_HS_Roof_01'
GROUND = 'SM_RO_UnderGround_01'
NAMES = Counter({BODY: 1, ROOF: 1, GROUND: 1})
BOUNDS = {BODY: (-7.1, -3.1, -2.81, 7.1, 3.1, 5.35),
          ROOF: (-3.03, .03, -2.71, 3.03, 3.96, 4.86)}
PANEL_THICKNESS = .12
TRANSFORM_TOLERANCE = .04
BOUNDS_TOLERANCE = .03
HEIGHT_TOLERANCE = .03


def _near(actual, expected, tolerance):
    return np.allclose(actual, expected, atol=tolerance, rtol=0)


def _relative(part, body):
    a, b, c, d, x, z = body['transform']
    u, v, w, t, px, pz = part['transform']
    return np.array([a*u+b*v, c*u+d*v, a*w+b*t, c*w+d*t,
                     a*(px-x)+b*(pz-z), c*(px-x)+d*(pz-z)])


def matches(slug, parts):
    if slug != 'rondo' or Counter(p['name'] for p in parts) != NAMES:
        return False
    items = {p['name']: p for p in parts}
    body = items[BODY]
    a, b, c, d = body['transform'][:4]
    if not _near([a*a+b*b, c*c+d*d, a*c+b*d, a*d-b*c],
                 [1, 1, 0, 1], .004):
        return False
    return (_near(_relative(items[ROOF], body), [1.2, 0, 0, 1, 3.5, 3], TRANSFORM_TOLERANCE)
            and _near(_relative(items[GROUND], body), [0, -1.17, 1.188, .006, 1.71, 3.28],
                      TRANSFORM_TOLERANCE))


def _valid(items, old):
    if 'roof_1' not in old or any(k.startswith('roof_') and k != 'roof_1' for k in old):
        return False
    if not all(_near(items[n]['local_bounds_m'], BOUNDS[n], BOUNDS_TOLERANCE) for n in BOUNDS):
        return False
    base = items[BODY]['origin_height_m']
    return (abs(items[ROOF]['origin_height_m'] - base - .36) < HEIGHT_TOLERANCE
            and abs(items[GROUND]['origin_height_m'] - base) < HEIGHT_TOLERANCE)


def _panel(part):
    left, front, _, right, back, top = part['local_bounds_m']
    mesh = Mesh(part)
    mesh.panel([(left, top-PANEL_THICKNESS, front), (right, top-PANEL_THICKNESS, front),
                (right, top-PANEL_THICKNESS, back), (left, top-PANEL_THICKNESS, back)],
               PANEL_THICKNESS)
    return mesh.faces('roof_0')


def build(parts, old, field):
    if not matches('rondo', parts):
        return None
    items = {p['name']: p for p in parts}
    if not _valid(items, old):
        return None
    roof = np.concatenate([_panel(items[BODY]), _panel(items[ROOF])])
    return {**{name: faces for name, faces in old.items() if name != 'roof_1'}, 'roof_0': roof}

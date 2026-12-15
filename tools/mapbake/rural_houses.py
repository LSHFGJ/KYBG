"""Recover the measured gable of a conservative Rondo residential family."""
from collections import Counter
import numpy as np

from forms import Mesh
from pitched import pitch

BODY = 'SM_NE_HS_House_01_M_Out'
DECO = 'SM_NE_Roof_Deco02'
WALL = 'SM_NE_wall_3x3_02'
OTHER_WALLS = ('SM_NE_wall_3x1_01', 'SM_NE_wall_3x1_02')
BOUNDS = np.array([-13.48, -8.26, -1.84, 11.21, 4.24, 5.97])
SECTION = (1, -8.14, -1.97, 4.15)
RISE = 2.16


def _rigid(transform):
    a, b, c, d = transform[:4]
    return (abs(a*a+b*b-1) < .003 and abs(c*c+d*d-1) < .003
            and abs(a*c+b*d) < .003 and a*d-b*c > .997)


def matches(slug, parts):
    if slug != 'rondo':
        return False
    counts = Counter(p['name'] for p in parts)
    valid = (counts[BODY] == 1 and counts[DECO] == 30 and counts[WALL] == 1
             and (counts[OTHER_WALLS[0]], counts[OTHER_WALLS[1]]) in ((0, 0), (2, 2))
             and set(counts) <= {BODY, DECO, WALL, *OTHER_WALLS})
    if not valid:
        return False
    body = next(p for p in parts if p['name'] == BODY)
    x, z = body['transform'][4:]
    return _rigid(body['transform']) and all(
        abs(p['transform'][4]-x) < 30 and abs(p['transform'][5]-z) < 30
        for p in parts)


def _roof_fits(body, roof):
    if not np.isfinite(roof).all() or np.ptp(roof[:, :, 1]) > .4:
        return False
    mesh = Mesh(body)
    local = (roof.reshape(-1, 3) - mesh.origin) @ np.linalg.inv(mesh.basis)
    low = local[:, (0, 2)].min(axis=0)
    high = local[:, (0, 2)].max(axis=0)
    return (abs(float(local[:, 1].max()) - BOUNDS[-1]) <= .1
            and np.all(low >= BOUNDS[:2]-.3)
            and np.all(high <= BOUNDS[3:5]+.3))


def build(parts, old, field):
    if not matches('rondo', parts):
        return None
    body = next(p for p in parts if p['name'] == BODY)
    if not np.allclose(body['local_bounds_m'], BOUNDS, atol=.06):
        return None
    roofs = [value for key, value in old.items() if key.startswith('roof_')]
    if len(roofs) != 1 or not len(roofs[0]) or not _roof_fits(body, roofs[0]):
        return None
    return pitch(body, old, SECTION, rise=RISE)

"""Restore the isolated Taego airport tent from its roof projections."""
import numpy as np
from forms import Mesh

NAME = 'SM_Tiger_AirPort_tent_01'
BOUNDS = [-10.62, -9.11, -3.1, 10.6, 9.08, 5.06]
HALF_WIDTH = 6.10
HALF_LENGTH = 4.93
RIDGE = 5.06
EAVE = 2.90
FLOOR = -0.10
THICKNESS = .08
POST_WIDTH = .10
GROUND_TOLERANCE = .55


def matches(slug, parts):
    if slug != 'taego' or len(parts) != 1 or parts[0]['name'] != NAME:
        return False
    a, b, c, d = parts[0]['transform'][:4]
    scale_x, scale_z = np.hypot(a, b), np.hypot(c, d)
    return (np.isfinite(parts[0]['transform']).all() and 0.8 <= scale_x <= 1.2 and 0.8 <= scale_z <= 1.2
            and abs(a*c+b*d) < .02 and a*d-b*c > 0)


def _ground_heights(part, field):
    mesh = Mesh(part)
    points = mesh.world([(x, FLOOR, z) for x in (-HALF_WIDTH, HALF_WIDTH)
                         for z in (-HALF_LENGTH, 0, HALF_LENGTH)])
    for east, up, south in points:
        ground = field.sample(east, south, raw=False)
        if not np.isfinite(ground) or abs(ground-up) > GROUND_TOLERANCE:
            return None
    return [field.sample(east, south, raw=False) - mesh.origin[1]
            for east, _, south in points]


def _geometry(part, ground):
    mesh = Mesh(part)
    for side, x in enumerate((-HALF_WIDTH, HALF_WIDTH)):
        points = [(x, EAVE, -HALF_LENGTH), (x, EAVE, HALF_LENGTH),
                  (0, RIDGE-THICKNESS, HALF_LENGTH), (0, RIDGE-THICKNESS, -HALF_LENGTH)]
        mesh.panel(points if x < 0 else points[::-1], THICKNESS)
        for index, z in enumerate((-HALF_LENGTH, 0, HALF_LENGTH)):
            mesh.box((x-POST_WIDTH/2, ground[side*3+index]-.03, z-POST_WIDTH/2),
                     (x+POST_WIDTH/2, EAVE+THICKNESS, z+POST_WIDTH/2))
    return {'roof_0': mesh.faces('roof_0'), 'wall_0': mesh.faces('wall_0')}


def build(parts, old, field):
    if not matches('taego', parts) or any(k.startswith('roof_') for k in old):
        return None
    part = parts[0]
    if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.03, rtol=0):
        return None
    allowed = {'wall_-1', 'wall_0', 'wall_1', 'slab_-1', 'slab_0', 'slab_1'}
    if set(old) != allowed:
        return None
    ground = _ground_heights(part, field)
    if ground is None:
        return None
    return _geometry(part, ground)

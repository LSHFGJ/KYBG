"""Restore the surveyed Vikendi crossing obscured by a forklift family."""
import numpy as np

import castle_spans as bridge
from forms import Mesh

FORK = 'SM_DO_Forklift'
SITES = [
    (FORK, [-.8192, -.5736, .5736, -.8192, 3294.38, 1310.55]),
    (bridge.A, [-.9986, .0523, -.0523, -.9986, 3288.43, 1315.14]),
    (bridge.B, [.9986, -.0523, .0523, .9986, 3321.08, 1313.42]),
    (bridge.B, [.9986, -.0523, .0523, .9986, 3288.42, 1315.14]),
    (bridge.A, [.9986, -.0523, .0523, .9986, 3419.03, 1308.3]),
    (bridge.B, [.9986, -.0523, .0523, .9986, 3419.04, 1308.3]),
    (bridge.B, [.9986, -.0523, .0523, .9986, 3386.39, 1310.01]),
    (bridge.B, [.9986, -.0523, .0523, .9986, 3353.73, 1311.72]),
]
FORK_BOUNDS = [-2.7, -.72, -.02, 1.8, .72, 2.64]


def matches(slug, parts):
    if slug != 'vikendi' or len(parts) != len(SITES):
        return False
    remaining = list(SITES)
    try:
        for part in parts:
            t = np.asarray(part['transform'], dtype=float)
            found = next((i for i, (name, ref) in enumerate(remaining)
                          if part['name'] == name and t.shape == (6,)
                          and np.allclose(t, ref, atol=.005, rtol=0)), None)
            if found is None:
                return False
            remaining.pop(found)
    except (KeyError, TypeError, ValueError):
        return False
    return True


def _forklift(part):
    if (abs(part['origin_height_m']-34.3) > .02 or
            not np.allclose(part['local_bounds_m'], FORK_BOUNDS, atol=.03, rtol=0)):
        raise ValueError('unexpected forklift dimensions')
    mesh = Mesh(part)
    mesh.box((-2.7, -.02, -.72), (1.8, 2.64, .72))
    return mesh.faces('wall_0')


def build(parts, old, field):
    if not matches('vikendi', parts) or not old or field is None:
        return None
    try:
        bridges = [p for p in parts if p['name'] != FORK]
        if any(abs(p['origin_height_m']-33.4) > .02 or
               not np.allclose(p['local_bounds_m'], bridge.BOUNDS[p['name']], atol=.03, rtol=0)
               for p in bridges):
            return None
        walls = [bridge._pier(part, field) for part in bridges]
        walls.extend(bridge._edges(part) for part in bridges)
        walls.append(_forklift(next(p for p in parts if p['name'] == FORK)))
        return {'wall_0': np.concatenate(walls), 'deck_0': bridge.deck(bridges, field)}
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, StopIteration):
        return None

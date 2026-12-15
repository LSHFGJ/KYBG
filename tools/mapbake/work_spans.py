"""Restore the reviewed Taego construction bridge west of the gap."""
from collections import defaultdict

import numpy as np

from forms import Mesh
from long_spans import BOUNDS, END, SPAN, GIRDER_EDGES

CONSTRUCTION = 'SM_Tiger_Bridge_Big_Construction_02'
FORK = 'SM_Tiger_Forklift1'
FRAME = (.955, .2967, -.4153, 1.337, 3620.69, 3155.84)
SITES = (
    (END, FRAME, 20.23, BOUNDS[END]),
    (SPAN, FRAME, 20.23, BOUNDS[SPAN]),
    (CONSTRUCTION, (.955, .2967, -.4153, 1.337, 3755.41, 3197.69),
     20.23, [-.02, -12.31, -7.11, 3.7, 12.31, 1.39]),
    (FORK, (.9848, -.1736, .1736, .9848, 3679.56, 3165.38),
     20.24, [-2.7, -.72, -.02, 1.8, .72, 2.64]),
)
GROUND_X = -40.
DECK_DEPTH = .7
PIERS = (54.27, 92.65, 138.86)
PIER_TOP = -7.17
CROSS_TOP = -6.24


def _same(part, site):
    try:
        transform = np.asarray(part['transform'], dtype=float)
        return (part['name'] == site[0] and transform.shape == (6,)
                and np.isfinite(transform).all()
                and np.allclose(transform, site[1], atol=.005, rtol=0))
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    if slug != 'taego' or len(parts) != len(SITES):
        return False
    remaining = list(SITES)
    for part in parts:
        index = next((i for i, site in enumerate(remaining) if _same(part, site)), None)
        if index is None:
            return False
        remaining.pop(index)
    return True


def _valid(part):
    site = next(site for site in SITES if _same(part, site))
    return (abs(part['origin_height_m'] - site[2]) <= .03
            and np.allclose(part['local_bounds_m'], site[3], atol=.03, rtol=0))


def _section(mesh, left, right, *, edges):
    x, h = left
    X, H = right
    for z, Z in zip(edges, edges[1:]):
        mesh.panel([(x, h-DECK_DEPTH, z), (X, H-DECK_DEPTH, z),
                    (X, H-DECK_DEPTH, Z), (x, h-DECK_DEPTH, Z)],
                   DECK_DEPTH, role='deck')


def _approach(mesh, field):
    edges = (-13.3, 0., 13.3)
    points = mesh.world([(GROUND_X, 0., z) for z in edges])
    heights = [field.sample(east, south) for east, _, south in points]
    if not all(np.isfinite(h) and 14. < h < 21. for h in heights):
        raise ValueError('unexpected approach terrain')
    for i in range(2):
        z, Z = edges[i:i+2]
        h, H = (height - mesh.origin[1] + .05 for height in heights[i:i+2])
        mesh.panel([(GROUND_X, h-DECK_DEPTH, z), (-22.44, 1.39-DECK_DEPTH, z),
                    (-22.44, 1.39-DECK_DEPTH, Z), (GROUND_X, H-DECK_DEPTH, Z)],
                   DECK_DEPTH, role='deck')


def _bridge(mesh, field):
    _approach(mesh, field)
    stations = [(-22.44, 1.39), (1.09, 1.39), (3.09, .35),
                (139.07, .35), (141.07, 1.39)]
    for a, b in zip(stations, stations[1:]):
        _section(mesh, a, b, edges=(-13.3, 13.3))
    _section(mesh, (141.07, 1.39), (144.77, 1.39), edges=(-12.31, 12.31))
    for back, front in GIRDER_EDGES:
        mesh.box((.9, -7.11, back), (141.07, .35-DECK_DEPTH, front))
    for x in PIERS:
        mesh.box((x-.75, PIER_TOP, GIRDER_EDGES[0][0]),
                 (x+.75, CROSS_TOP, GIRDER_EDGES[1][1]))


def _forklift(part):
    mesh = Mesh(part)
    mesh.box((-2.7, -.02, -.72), (1.8, 2.64, .72))
    return mesh


def build(parts, old, field):
    if not matches('taego', parts) or not old or field is None:
        return None
    try:
        if not all(_valid(part) for part in parts):
            return None
        frame = Mesh(next(part for part in parts if part['name'] == SPAN))
        _bridge(frame, field)
        fork = _forklift(next(part for part in parts if part['name'] == FORK))
        layers = defaultdict(list)
        for mesh in (frame, fork):
            for layer in mesh.layers:
                layers[layer].append(mesh.faces(layer))
        return {name: np.concatenate(values).astype('<f4')
                for name, values in layers.items()}
    except (KeyError, TypeError, ValueError, StopIteration, AttributeError):
        return None

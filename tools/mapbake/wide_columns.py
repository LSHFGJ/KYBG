"""Fit independent column heads to the underside of the two Rondo fork decks."""
import numpy as np

from forms import Mesh
from survey import heights

NAME = "NE_Overpass_Column_01"
SITES = (
    ((0., 1., -1., 0., 4517.10, 3393.04, 15.30),
     (0., 1., -1., 0., 4530.93, 3393.04, 15.30),
     (.64, -.113, .113, .64, 4542.88, 3436.23, 18.95)),
    ((0., 1., -1., 0., 4516.93, 3796.85, 15.30),
     (0., 1., -1., 0., 4530.46, 3796.85, 15.30),
     (-.64, -.113, .113, -.64, 4542.87, 3755.98, 19.03)),
)
BOUNDS = (-6.01, -1.04, 0., 6.01, 1.04, 14.54)
DECK_M = 32.28
BEARING_M = DECK_M - .25 + .04


def _placement(part):
    if part["name"] != NAME:
        return None
    row = [*part["transform"], part["origin_height_m"]]
    for group, entries in enumerate(SITES):
        for index, placed in enumerate(entries):
            if np.allclose(row, placed, atol=.015, rtol=0):
                return group, index
    return None


def _ring(width, depth, y):
    return [(-width, y, -depth), (width, y, -depth), (width, y, depth), (-width, y, depth)]


def _body(part, deck):
    # Preserve the surveyed shaft and shoulder at the 0 and 11 metre cuts.
    # The unadjusted outlines stop below the main road and pierce both exits.
    mesh = Mesh(part)
    base = mesh.origin[1]
    cuts = [s["height_m"] - base for s in part["sections"]]
    if len(cuts) != 2 or not np.allclose(cuts, [0., 11.], atol=.025):
        raise ValueError("changed column sections")
    if not np.allclose(part["local_bounds_m"], BOUNDS, atol=.025):
        raise ValueError("changed column footprint")
    top = BEARING_M - base
    rings = [_ring(1.73, .96, 0.), _ring(1.73, .96, 8.5), _ring(4.13, 1.04, 11.),
             _ring(6.01, 1.04, top-.6), _ring(6.01, 1.04, top)]
    seats = mesh.world(rings[-1] + [(0., top, 0.)])[:, ::2]
    if not np.allclose(heights(deck, seats), DECK_M, atol=.025, rtol=0):
        raise ValueError("column lies outside the verified deck")
    sides = [rings[0], rings[-1][::-1]]
    for lo, hi in zip(rings, rings[1:]):
        for i in range(4):
            sides.append([lo[i-1], hi[i-1], hi[i], lo[i]])
    return mesh.world(sides)[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3, 3).astype("<f4")


def fit(instances, deck):
    selected = [(p, key) for p in instances if (key := _placement(p)) is not None]
    keys = sorted(key for _, key in selected)
    if not any(keys == [(i, j) for j in range(len(group))] for i, group in enumerate(SITES)):
        raise ValueError("incomplete fork supports")
    return {p["key"]: _body(p, deck) for p, _ in selected}


def for_spans(instances, reports, horizons):
    for index, note in enumerate(reports):
        if note["kind"] == "wide_span":
            return fit(instances, horizons[index][1]["deck_0"])
    return {}

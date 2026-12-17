"""Trim the reviewed Taego Town 12 floor to its own building outline."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import Mesh

HOUSE = 'SM_Tiger_Town_12'
NEIGHBOUR = 'SM_Tiger_Town_05_B1'
CABINET = 'Heaven_CabinetFloor02'
PLACEMENTS = {
    HOUSE: [[-.7071, .7071, -.7071, -.7071, 760.74, 4368.9]],
    NEIGHBOUR: [[-.7071, .7071, -.7071, -.7071, 772.31, 4360.26]],
    CABINET: [[.7071, -.7071, .7071, .7071, 774.13, 4358.33],
              [.7071, .7071, -.7071, .7071, 775.79, 4359.35]],
}
BOUNDS = [-10.78, -10.31, -5, 6.32, 4.8, 9.5]


def matches(slug, parts):
    if slug != 'taego' or not parts:
        return False
    try:
        if Counter(p['name'] for p in parts) != {HOUSE: 1, NEIGHBOUR: 1, CABINET: 2}:
            return False
        for name, anchors in PLACEMENTS.items():
            actual = [np.asarray(p['transform'], dtype=float) for p in parts if p['name'] == name]
            if any(a.shape != (6,) or not np.isfinite(a).all() for a in actual):
                return False
            if any(not any(np.allclose(a, x, atol=.01, rtol=0) for a in actual) for x in anchors):
                return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _plan(faces):
    horizontal = faces[np.ptp(faces[:, :, 1], axis=1) < .001]
    return unary_union([Polygon(t[:, [0, 2]]) for t in horizontal])


def _valid_slab(slab):
    if not isinstance(slab, np.ndarray) or slab.ndim != 3:
        return False
    if slab.shape[1:] != (3, 3) or not len(slab) or not np.isfinite(slab).all():
        return False
    return bool(np.allclose([slab[:, :, 1].min(), slab[:, :, 1].max()],
                            [16.88, 17.1], atol=.02, rtol=0))


def _reviewed_plan(house, neighbour, slab):
    hp = Polygon(house['outlines'][0]).buffer(0)
    npoly = Polygon(neighbour['outlines'][0]).buffer(0)
    if hp.intersection(npoly).area > 10 or hp.area < 250 or npoly.area < 100:
        return None
    if _plan(slab).symmetric_difference(hp.union(npoly)).area > 2:
        return None
    return hp


def build(parts, old, field):
    if not matches('taego', parts):
        return None
    try:
        house = next(p for p in parts if p['name'] == HOUSE)
        neighbour = next(p for p in parts if p['name'] == NEIGHBOUR)
        slab = old['slab_2']
        if not np.allclose(house['local_bounds_m'], BOUNDS, atol=.02, rtol=0):
            return None
        if abs(house['origin_height_m'] - 10.6) > .02:
            return None
        if not _valid_slab(slab):
            return None
        hp = _reviewed_plan(house, neighbour, slab)
        if hp is None:
            return None
        mesh = Mesh(house)
        mesh.footprint(house, .22, top=6.5, role='slab')
        replacement = mesh.faces('slab_0')
        if not len(replacement) or _plan(replacement).symmetric_difference(hp).area > 1:
            return None
        return {**old, 'slab_2': replacement}
    except (KeyError, TypeError, ValueError, StopIteration, IndexError):
        return None

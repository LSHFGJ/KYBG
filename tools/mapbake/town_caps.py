"""Restore the measured main roof of Taego's standard Tiger Town 11bb group."""
from collections import Counter

import numpy as np
from shapely.affinity import affine_transform
from shapely.geometry import Polygon, box

from forms import prism

HOUSE = 'SM_Tiger_Town_11bb'
TRIM = 'SM_Tiger_HS_Roof_trim_A_'
NAMES = {HOUSE: 1, TRIM + '01': 19, TRIM + '02': 4, TRIM + '03': 4,
         'store-front_roof': 1, 'SM_Tiger_town_gascontainer_01': 1}
SITES = ((2325.88, 2430.84), (2393.11, 2458.05), (2411.32, 2518.10),
         (3471.59, 5004.54), (4521.98, 2455.48), (4601.83, 2475.88),
         (3413.03, 5308.95), (3429.57, 5184.30), (6439.24, 4414.25),
         (3303.44, 5096.73), (6520.12, 6071.83), (3123.89, 2683.58),
         (5210.11, 5953.35), (6397.29, 5598.28), (2371.35, 3879.04),
         (4685.74, 6792.42))
BOUNDS = (-22.03, -15.25, -3.0, .88, 1.0, 8.16)
HOLE = box(-21.10, -14.27, -18.15, -9.87)
ROOF_BOTTOM = 8.06
ROOF_TOP = 8.13


def _placement(parts):
    transforms = np.asarray([p['transform'] for p in parts], dtype=float)
    if transforms.ndim != 2 or transforms.shape[1] != 6 or not np.isfinite(transforms).all():
        return False
    house = next(p for p in parts if p['name'] == HOUSE)
    t = np.asarray(house['transform'], dtype=float)
    matrix = t[:4].reshape(2, 2)
    return (np.any(np.all(np.abs(np.asarray(SITES) - t[4:]) <= .02, axis=1))
            and np.allclose(matrix @ matrix.T, np.eye(2), atol=.003, rtol=0)
            and np.linalg.det(matrix) > .99
            and np.linalg.norm(transforms[:, 4:] - t[4:], axis=1).max() < 30)


def matches(slug, parts):
    if slug != 'taego' or not parts:
        return False
    try:
        names = Counter(p['name'] for p in parts)
        gas = 'SM_Tiger_town_gascontainer_01'
        if names[gas] == 2:
            names[gas] = 1
        return names == NAMES and _placement(parts)
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _has_expected_hole(holes):
    return any(h.hausdorff_distance(HOLE) < .05 for h in holes)


def _roof_plan(house):
    facets = [f for f in house['roof_facets'] if abs(f['shade'] - .81) < .001]
    if len(facets) != 1:
        return None
    rings = facets[0]['outlines']
    if len(rings) < 2:
        return None
    t = np.asarray(house['transform'], dtype=float)
    matrix = t[:4].reshape(2, 2)
    local = [(np.asarray(ring, dtype=float) - t[4:]) @ np.linalg.inv(matrix)
             for ring in rings]
    holes = [Polygon(ring).buffer(0) for ring in local[1:]]
    if not _has_expected_hole(holes):
        return None
    shell = Polygon(local[0]).buffer(0)
    if not np.allclose(shell.bounds, (-22., -15.2, .84, .61), atol=.12):
        return None
    for hole in holes:
        shell = shell.difference(hole)
    if not 330 < shell.area < 350:
        return None
    a, b, c, d, east, south = t
    return affine_transform(shell, (a, c, b, d, east, south))


def build(parts, old, field):
    if not matches('taego', parts):
        return None
    try:
        house = next(p for p in parts if p['name'] == HOUSE)
        if not np.allclose(house['local_bounds_m'], BOUNDS, atol=.02, rtol=0):
            return None
        height = float(house['origin_height_m'])
        trims = [p['origin_height_m'] for p in parts if p['name'] == TRIM + '01']
        if not np.isfinite(height) or not np.all(np.abs(np.asarray(trims) - height - 7.91) < .15):
            return None
        plan = _roof_plan(house)
        if plan is None:
            return None
        faces = prism(plan, bottom=height + ROOF_BOTTOM, top=height + ROOF_TOP)
        if not len(faces):
            return None
        result = dict(old)
        result['roof_0'] = np.concatenate((old.get('roof_0', np.empty((0, 3, 3), dtype='<f4')), faces)).astype('<f4')
        return result
    except (KeyError, TypeError, ValueError, StopIteration):
        return None

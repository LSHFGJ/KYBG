"""Separate the two surveyed rows of tanks from their common concrete apron."""
from collections import Counter, defaultdict

import numpy as np
from shapely import polygons, union_all

from pitched import _clean, _clip
from port_slabs import _engine as isolate

TALL = 'SM_Baltic_Military_Silo_Fuel_01'
SHORT = TALL + '_shorty'
BASE = 'SM_Baltic_Military_Base_Etc01'
COUNTS = Counter({TALL: 4, SHORT: 4, BASE: 1})
BASE_PIVOT = (4655.06, 6304.32)
SITES = {TALL: ((4642.40, 4658.50, 4674.70, 4691.10), 6291.9),
         SHORT: ((4642.00, 4658.40, 4674.60, 4690.70), 6308.4)}
TOPS = {TALL: 16.92, SHORT: 8.25, BASE: 2.08}
CUTS = {TALL: 13.75, SHORT: 5.10}
BATCHES = {'slab_0', 'slab_1', 'slab_2', 'wall_0', 'wall_1', 'wall_2', 'roof_2'}
PIVOT_ERROR = .15
TOP_ERROR = .03
SURVEY_ERROR = .20


def _rows(parts):
    for name, (east, south) in SITES.items():
        points = sorted(tuple(p['transform'][4:]) for p in parts if p['name'] == name)
        targets = [(x, south) for x in east]
        if not np.allclose(points, targets, atol=PIVOT_ERROR, rtol=0):
            return False
    return True


def matches(slug, parts):
    if slug != 'erangel' or Counter(p['name'] for p in parts) != COUNTS:
        return False
    base = next(p for p in parts if p['name'] == BASE)
    return np.allclose(base['transform'][4:], BASE_PIVOT, atol=PIVOT_ERROR, rtol=0) and _rows(parts)


def _footprint(faces):
    top = faces[:, :, 1].max()
    flat = faces[np.all(faces[:, :, 1] == top, axis=1)]
    return top, union_all(polygons(flat[:, :, ::2]))


def _same_apron(a, b):
    level, plan = _footprint(a)
    expected, floor = _footprint(b)
    return level == expected and plan.equals(floor)


def _survey(parts, old, field):
    if field is None or set(old) != BATCHES or len(old['roof_2']) != 10:
        return False
    if not np.isclose(old['roof_2'][:, :, 1].max(), TOPS[TALL], atol=TOP_ERROR):
        return False
    for part in parts:
        level = TOPS[part['name']]
        if abs(part['vertical_bounds_m'][1]-level) > TOP_ERROR:
            return False
        if part['name'] != BASE:
            sample = field.sample(*part['transform'][4:], raw=True)
            if not np.isclose(sample, level, atol=SURVEY_ERROR):
                return False
    return True


def _shell(part, field, ground):
    # Reuse the independent model's cut. Only tall tanks have a second
    # generated wall batch. Short shells need to reach down to the apron.
    single = isolate([part], field)
    tall = part['name'] == TALL
    plate = single['slab_1' if tall else 'slab_0']
    cut = float(plate[:, :, 1].max())
    if abs(cut - CUTS[part['name']]) > TOP_ERROR:
        return None
    wall = single['wall_0'].copy()
    if tall:
        lower, upper = wall, single['wall_1']
    else:
        y = wall[:, :, 1]
        y[y == y.min()] = ground
        lower = _clean(_clip(wall, cut-y))
        upper = _clean(_clip(wall, y-cut))
    lid = plate.copy()
    lid[:, :, 1] += part['vertical_bounds_m'][1]-cut
    return dict(wall_0=lower, wall_1=upper, slab_1=plate, roof_1=lid)


def build(parts, old, field):
    if not matches('erangel', parts) or not _survey(parts, old, field):
        return None
    apron = next(p for p in parts if p['name'] == BASE)
    standalone = isolate([apron], field)
    if not _same_apron(standalone['slab_0'], old['slab_0']):
        return None
    layers = defaultdict(list, wall_0=[standalone['wall_0']])
    ground = float(old['slab_0'][:, :, 1].max())
    tanks = list(parts)
    tanks.remove(apron)
    for part in tanks:
        shell = _shell(part, field, ground)
        if not shell:
            return None
        for name, faces in shell.items():
            layers[name].append(faces)
    result = {name: np.concatenate(values) for name, values in layers.items()}
    return dict(result, slab_0=old['slab_0'])

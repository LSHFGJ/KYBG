"""Remove the chimney-triggered full-footprint plate on one Vikendi house."""
from collections import Counter

import numpy as np

HOUSE = 'SM_VK_HS_L_Residential_05'
CHIMNEY = 'SM_DO_Chimney_02'
NAMES = Counter({HOUSE: 1, CHIMNEY: 2, 'DO_Roof_Trim03': 34,
                 'SM_DO_BigWallElectricBox_01': 1})
COMPANIONS = {'SM_DO_Rack_01', 'SM_VK_Farm_WoodStorage', 'SM_VK_HS_Campsite_01'}
COMPANION_DISTANCE = 16.0
COMPANION_LOW = -3.0
COMPANION_HIGH = 3.85
OFFSETS = ((-4.56, -4.04), (1.20, 2.69))
HEIGHTS = (.24, 4.15, 6.99)
TOLERANCE = .16


def _matching_names(slug, parts):
    names = Counter(p.get('name') for p in parts)
    extra = names - NAMES
    return not (slug != 'vikendi' or names - extra != NAMES
                or (extra and (sum(extra.values()) != 1 or not set(extra) <= COMPANIONS)))


def matches(slug, parts):
    if not _matching_names(slug, parts):
        return False
    try:
        transforms = [np.asarray(p['transform'], dtype=float) for p in parts]
        if any(t.shape != (6,) or not np.isfinite(t).all() for t in transforms):
            return False
        house = next(t for p, t in zip(parts, transforms) if p['name'] == HOUSE)
        if any(np.linalg.norm(t[4:] - house[4:]) > COMPANION_DISTANCE
               for p, t in zip(parts, transforms) if p['name'] in COMPANIONS):
            return False
        basis = house[:4].reshape(2, 2)
        if not np.allclose(basis @ basis.T, np.eye(2), atol=.005, rtol=0):
            return False
        if not np.isclose(np.linalg.det(basis), 1, atol=.005, rtol=0):
            return False
        offsets = sorted(tuple((t[4:] - house[4:]) @ np.linalg.inv(basis))
                         for p, t in zip(parts, transforms) if p['name'] == CHIMNEY)
        return np.allclose(offsets, OFFSETS, atol=.12, rtol=0)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _companion_clear(parts, height):
    for part in parts:
        if part['name'] not in COMPANIONS:
            continue
        low, high = np.asarray(part['vertical_bounds_m'], dtype=float) - height
        if (not np.isfinite([low, high]).all() or low > high
                or low < COMPANION_LOW or high > COMPANION_HIGH):
            return False
    return True


def _plates(old, height):
    slabs = [(k, a) for k, a in old.items() if k.startswith('slab_')]
    if len(slabs) != 3:
        return None
    if any(not isinstance(a, np.ndarray) or a.ndim != 3 or a.shape[1:] != (3, 3)
           or not a.size or not np.isfinite(a).all() for _, a in slabs):
        return None
    slabs.sort(key=lambda x: float(x[1][:, :, 1].max()))
    tops = [float(a[:, :, 1].max()) - height for _, a in slabs]
    if not np.allclose(tops, HEIGHTS, atol=TOLERANCE, rtol=0):
        return None
    xy = [np.unique(a[:, :, (0, 2)].reshape(-1, 2), axis=0) for _, a in slabs[1:]]
    if any(x.shape != xy[0].shape or not np.allclose(x, xy[0], atol=.01, rtol=0)
           for x in xy[1:]):
        return None
    return slabs[-1][0], height + tops[-1]


def _access_clear(group, top):
    if not isinstance(group, dict) or not all(k in group for k in ('doors', 'details', 'fixtures')):
        return False
    try:
        if any(abs(float(d['height_m']) - top) < .6 for d in group['doors']):
            return False
        for part in group['details'] + group['fixtures']:
            name = part['name'].lower()
            if not any(word in name for word in ('stair', 'ladder', 'door', 'balcony', 'landing')):
                continue
            bounds = part.get('vertical_bounds_m')
            low, high = bounds if bounds is not None else (part['origin_height_m'],) * 2
            if float(low) <= top + .6 and float(high) >= top - .6:
                return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _heights(house, parts, height):
    cuts = [float(s['height_m']) for s in house['sections']]
    chimney = sorted(float(p['origin_height_m']) for p in parts if p['name'] == CHIMNEY)
    if not np.isfinite([height, *cuts, *chimney]).all() or len(cuts) != 1:
        return None
    if not np.allclose(np.array(chimney) - height, HEIGHTS[1:], atol=TOLERANCE, rtol=0):
        return None
    return cuts, chimney


def build(parts, old, field, *, group=None):
    if not matches('vikendi', parts):
        return None
    try:
        house = next(p for p in parts if p['name'] == HOUSE)
        height = float(house['origin_height_m'])
        if not _companion_clear(parts, height):
            return None
        heights = _heights(house, parts, height)
        if heights is None:
            return None
        cuts, chimney = heights
        plate = _plates(old, height)
        if plate is None or abs(cuts[0] - height - .2) > .08:
            return None
        key, top = plate
        if abs(top - chimney[-1]) > .04 or not _access_clear(group, top):
            return None
        return {name: faces for name, faces in old.items() if name != key}
    except (KeyError, TypeError, ValueError, StopIteration):
        return None

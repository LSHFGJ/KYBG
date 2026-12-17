"""Remove a chimney-induced upper plate from a verified Vikendi house family."""
from collections import Counter

import numpy as np

BODY = 'SM_VK_Town_Residential_02'
CHIMNEY = 'SM_DO_Chimney_02'
FAMILY = {BODY: 1, CHIMNEY: 1, 'DO_Roof_Trim02': 47,
          'SM_VK_Castle_Bridge_EdgeDetail_02': 4}
STAIRS = {'MH_Stair_b', 'AlpineHouse_Stair_f'}
HEIGHT_MARGIN = .75
TOLERANCE = .08


def matches(slug, parts):
    if slug != 'vikendi' or Counter(p['name'] for p in parts) != FAMILY:
        return False
    transforms = _valid_transforms(parts)
    if transforms is None:
        return False
    return _positions_match(_part(parts, BODY), _part(parts, CHIMNEY), transforms)


def _valid_transforms(parts):
    transforms = [np.asarray(p['transform'], dtype=float) for p in parts]
    if any(t.shape != (6,) or not np.isfinite(t).all() for t in transforms):
        return None
    return transforms


def _positions_match(body, chimney, transforms):
    a, b, c, d, x, z = body['transform']
    basis = np.array([[a, b], [c, d]])
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.025) or np.linalg.det(basis) < .975:
        return False
    local = (np.array(chimney['transform'][4:6]) - [x, z]) @ basis.T
    if not np.allclose(local, [5.48, -3.47], atol=.08):
        return False
    return all(np.max(np.abs((t[4:6] - [x, z]) @ basis.T)) < 12 for t in transforms)


def _access_clear(group, ceiling):
    if not {'doors', 'details'} <= group.keys():
        return False
    limit = ceiling - HEIGHT_MARGIN
    return (all(_door_below(door, limit) for door in group['doors'])
            and all(_stair_below(detail, limit) for detail in group['details']))


def _door_below(door, limit):
    height = door.get('height_m')
    return not (height is None or not np.isfinite(height) or height >= limit)


def _stair_below(detail, limit):
    if detail.get('name') not in STAIRS or len(detail.get('vertical_bounds_m', ())) != 2:
        return False
    high = detail['vertical_bounds_m'][1]
    return not (not np.isfinite(high) or high >= limit)


def _same_plate(lower, upper, *, low, high):
    if lower.shape != (456, 3, 3) or upper.shape != lower.shape:
        return False
    if not np.isfinite(lower).all() or not np.isfinite(upper).all():
        return False
    lows, highs = np.unique(lower[:, :, 1]), np.unique(upper[:, :, 1])
    if len(lows) != 2 or len(highs) != 2:
        return False
    if not (np.allclose(lows, [low - .22, low], atol=.02)
            and np.allclose(highs, [high - .22, high], atol=.02)):
        return False
    xy = lambda a: np.unique(a[:, :, [0, 2]].reshape(-1, 2), axis=0)
    return np.array_equal(xy(lower), xy(upper))


def _section_heights(parts):
    body = _part(parts, BODY)
    chimney = _part(parts, CHIMNEY)
    body_cuts = [s['height_m'] for s in body['sections']]
    chimney_cuts = [s['height_m'] for s in chimney['sections']]
    if len(body_cuts) != 1 or len(chimney_cuts) != 1:
        return None
    low, high = body_cuts[0], chimney_cuts[0]
    if abs(high - low - 4.79) > TOLERANCE or abs(high - chimney['origin_height_m']) > TOLERANCE:
        return None
    return low, high


def _part(parts, name):
    return next(p for p in parts if p['name'] == name)


def _storeys_align(group, *, low, high):
    storeys = group.get('storeys', [])
    if len(storeys) != 2 or [s['level'] for s in storeys] != [0, 1]:
        return False
    return not (abs(storeys[0]['base'] - low) > TOLERANCE
                or abs(storeys[1]['base'] - high) > TOLERANCE)


def build(parts, old, field, *, group):
    if not matches('vikendi', parts):
        return None
    heights = _section_heights(parts)
    if heights is None:
        return None
    low, high = heights
    if not _storeys_align(group, low=low, high=high):
        return None
    if not _access_clear(group, high) or 'slab_0' not in old or 'slab_1' not in old:
        return None
    if not _same_plate(old['slab_0'], old['slab_1'], low=group['storeys'][0]['base'], high=high):
        return None
    return {name: faces for name, faces in old.items() if name != 'slab_1'}

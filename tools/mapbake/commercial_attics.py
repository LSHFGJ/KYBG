"""Remove a chimney-induced attic plate from the Vikendi commercial building."""
from collections import Counter

import numpy as np

from winter_attics import _access_clear

HOUSE = 'SM_VK_Town_Commercial_01'
CHIMNEY = 'SM_DO_Chimney_02'
NAMES = Counter({HOUSE: 1, CHIMNEY: 1, 'DO_Roof_Trim03': 17,
                 'SM_DO_Bakery': 4, 'SM_DO_BigWallElectricBox_01': 1})
CUTS = np.array([-4., .5, 4., 7.5, 10.5])
SLABS = np.array([-4., .56, 4.05, 7.5, 10.5, 13.01])


def _valid_transform(transform):
    return transform.shape == (6,) and np.isfinite(transform).all()


def matches(slug, parts):
    if slug != 'vikendi' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    try:
        transforms = [np.asarray(p['transform'], dtype=float) for p in parts]
        if any(not _valid_transform(t) for t in transforms):
            return False
        house = next(t for p, t in zip(parts, transforms) if p['name'] == HOUSE)
        chimney = next(t for p, t in zip(parts, transforms) if p['name'] == CHIMNEY)
        basis = house[:4].reshape(2, 2)
        if not np.allclose(basis @ basis.T, np.eye(2), atol=.005, rtol=0):
            return False
        if not np.isclose(np.linalg.det(basis), 1, atol=.005, rtol=0):
            return False
        offset = (chimney[4:] - house[4:]) @ np.linalg.inv(basis)
        return (np.allclose(offset, [1.16, -5.01], atol=.15, rtol=0)
                and all(np.linalg.norm(t[4:] - house[4:]) < 20 for t in transforms))
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _valid_faces(a):
    return (isinstance(a, np.ndarray) and a.ndim == 3 and a.shape[1:] == (3, 3)
            and bool(a.size) and np.isfinite(a).all())


def _plate(old, height):
    slabs = [(k, v) for k, v in old.items() if k.startswith('slab_')]
    if len(slabs) != len(SLABS):
        return None
    if any(not _valid_faces(a) for _, a in slabs):
        return None
    slabs.sort(key=lambda item: float(item[1][:, :, 1].max()))
    tops = np.array([a[:, :, 1].max() - height for _, a in slabs])
    if not np.allclose(tops, SLABS, atol=.12, rtol=0):
        return None
    anchors = [slabs[i][1] for i in (0, 1, 4, 5)]
    if any(a.shape != (144, 3, 3) for a in anchors):
        return None
    points = [np.unique(a[:, :, (0, 2)].reshape(-1, 2), axis=0) for a in anchors]
    if any(p.shape != points[0].shape or not np.allclose(p, points[0], atol=.01, rtol=0)
           for p in points[1:]):
        return None
    return slabs[-1][0]


def _height(parts):
    house = next(p for p in parts if p['name'] == HOUSE)
    chimney = next(p for p in parts if p['name'] == CHIMNEY)
    height = float(house['origin_height_m'])
    cuts = np.array([s['height_m'] for s in house['sections']], dtype=float)
    if cuts.shape != CUTS.shape or not np.isfinite(cuts).all():
        return None
    if not np.allclose(cuts - height, CUTS, atol=.1, rtol=0):
        return None
    if not np.isclose(float(chimney['origin_height_m']) - height, 13.01, atol=.1):
        return None
    return height


def _facilities_clear(group, top):
    for part in group['details'] + group['fixtures']:
        bounds = np.asarray(part['vertical_bounds_m'], dtype=float)
        if bounds.shape != (2,) or not np.isfinite(bounds).all():
            return False
        if bounds[0] > bounds[1] or bounds[0] <= top + .6 and bounds[1] >= top - .6:
            return False
    return True


def _replacement(old, height, group):
    key = _plate(old, height)
    if key != 'slab_4' or not _access_clear(group, height + SLABS[-1]):
        return None
    if not _facilities_clear(group, height + SLABS[-1]):
        return None
    if 'wall_3' not in old or 'wall_4' not in old or 'roof_4' not in old:
        return None
    if 'roof_3' in old:
        return None
    result = {k: v for k, v in old.items() if k not in (key, 'wall_4', 'roof_4')}
    result['wall_3'] = np.concatenate((old['wall_3'], old['wall_4']))
    result['roof_3'] = old['roof_4']
    return result


def build(parts, old, field, *, group=None):
    if not matches('vikendi', parts):
        return None
    try:
        height = _height(parts)
        if height is None:
            return None
        return _replacement(old, height, group)
    except (KeyError, TypeError, ValueError, StopIteration):
        return None

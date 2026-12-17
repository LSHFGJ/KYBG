"""Remove the chimney-induced attic plate in one Vikendi residence family."""
from collections import Counter

import numpy as np

from commercial_attics import _facilities_clear
from winter_attics import _access_clear

PREFIX = 'SM_VK_Town_Residential_06_'
HOUSE = PREFIX + 'R1'
CHIMNEY = 'SM_DO_Chimney_01'
NAMES = Counter({PREFIX + '1F': 1, PREFIX + '2F': 1, HOUSE: 1,
                 CHIMNEY: 1, 'SM_DO_Closet': 2, 'DO_Roof_Trim02': 49})
CUTS = (.5, 4., 7.55)
TOP = 10.98


def _part_placement(part, transform, *, house, inv):
    offset = (transform[4:] - house[4:]) @ inv
    if np.linalg.norm(offset) > 20:
        return False
    if part['name'] in (PREFIX + '1F', PREFIX + '2F'):
        if not np.allclose(transform, house, atol=.03, rtol=0):
            return False
    if part['name'] == CHIMNEY and not np.allclose(offset, (-2.66, 5), atol=.08, rtol=0):
        return False
    return True


def _placements(parts):
    transforms = [np.asarray(p['transform'], dtype=float) for p in parts]
    if any(t.shape != (6,) or not np.isfinite(t).all() for t in transforms):
        return False
    house = next(t for p, t in zip(parts, transforms) if p['name'] == HOUSE)
    basis = house[:4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.005, rtol=0):
        return False
    if not np.isclose(np.linalg.det(basis), 1, atol=.005, rtol=0):
        return False
    inv = np.linalg.inv(basis)
    return all(_part_placement(p, t, house=house, inv=inv) for p, t in zip(parts, transforms))


def matches(slug, parts):
    if slug != 'vikendi' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    try:
        return _placements(parts)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _house_cuts(parts, base):
    for suffix, cut in zip(('1F', '2F', 'R1'), CUTS):
        part = next(p for p in parts if p['name'] == PREFIX + suffix)
        sections = part['sections']
        if len(sections) != 1 or abs(float(part['origin_height_m']) - base) > .03:
            return False
        if abs(float(sections[0]['height_m']) - base - cut) > .04:
            return False
    return True


def _storeys(group, base):
    floors = group['storeys']
    if [s['level'] for s in floors] != [0, 1, 2, 3]:
        return False
    heights = np.array([s['base'] for s in floors], dtype=float)
    if not np.isfinite(heights).all() or not np.allclose(heights - base, (.54, 4.05, 7.55, TOP), atol=.08, rtol=0):
        return False
    if [p['name'] for p in floors[3]['parts']] != [CHIMNEY]:
        return False
    chimney = floors[3]['parts'][0]
    cuts = chimney['sections']
    if len(cuts) != 1 or abs(float(cuts[0]['height_m']) - base - TOP) > .08:
        return False
    return True


def _levels(parts, group):
    house = next(p for p in parts if p['name'] == HOUSE)
    base = float(house['origin_height_m'])
    if not _house_cuts(parts, base) or not _storeys(group, base):
        return None
    return base


def _plates(old, base):
    for key, height in (('slab_2', CUTS[2]), ('slab_3', TOP)):
        faces = old[key]
        if not isinstance(faces, np.ndarray) or faces.shape != (12, 3, 3) or not np.isfinite(faces).all():
            return False
        if abs(float(faces[:, :, 1].max()) - base - height) > .08:
            return False
    points = [np.unique(old[k][:, :, (0, 2)].reshape(-1, 2), axis=0) for k in ('slab_2', 'slab_3')]
    return points[0].shape == points[1].shape and np.allclose(points[0], points[1], atol=.01, rtol=0)


def _valid_upper_layers(old):
    if any(k not in old for k in ('wall_2', 'wall_3', 'roof_3')) or 'roof_2' in old:
        return False
    return not any(not isinstance(old[k], np.ndarray) or old[k].ndim != 3
                   or old[k].shape[1:] != (3, 3) or not old[k].size
                   or not np.isfinite(old[k]).all() for k in ('wall_2', 'wall_3', 'roof_3'))


def _access_layers_clear(old, base):
    for key, faces in old.items():
        if key.split('_', 1)[0] in ('stair', 'balcony', 'deck') and len(faces):
            if not np.isfinite(faces).all() or faces[:, :, 1].max() >= base + TOP - .6:
                return False
    return True


def _replacement(old):
    result = {k: v for k, v in old.items() if k not in ('slab_3', 'wall_3', 'roof_3')}
    result['wall_2'] = np.concatenate((old['wall_2'], old['wall_3']))
    result['roof_2'] = old['roof_3']
    return result


def build(parts, old, field, *, group=None):
    if not group or not matches('vikendi', parts):
        return None
    try:
        base = _levels(parts, group)
        if base is None or not _plates(old, base):
            return None
        if not _access_clear(group, base + TOP) or not _facilities_clear(group, base + TOP):
            return None
        if not _valid_upper_layers(old):
            return None
        if not _access_layers_clear(old, base):
            return None
        return _replacement(old)
    except (KeyError, TypeError, ValueError, StopIteration, IndexError):
        return None

"""Remove the tower-height roof erroneously extended across two castle bridges."""
from collections import Counter

import numpy as np
import outer_decks

PREFIX = 'SM_VK_Castle_Bridge_'
SITES = (
    (52.29, (5255.61, 5257.98), (0.9848, -0.1736, 0.1736, 0.9848)),
    (51.43, (5409.38, 4922.39), (-0.0872, -0.9962, 0.9962, -0.0872)),
)
COUNTS = Counter({'A01': 2, 'A02': 1, 'A03': 1, 'EdgeDetail_01': 8, 'EdgeDetail_02': 5})
TOWER_HALF_WIDTH = 3.1
# Bounds of the two source decoration models, in their own horizontal frame.
DETAIL_BOUNDS = {'EdgeDetail_01': (-.75, -.19, .12, .76),
                 'EdgeDetail_02': (-.24, -.28, .28, 3.38)}
ROOF_EXTENT = (46., 15.)
PASSAGE_HALF_WIDTH = 6.5

def _site(parts):
    if len(parts) != 17:
        return None
    try:
        return _find_site(parts)
    except (KeyError, TypeError, ValueError, StopIteration):
        return None


def _counts_match(parts):
    names = Counter(p['name'].removeprefix(PREFIX) for p in parts if p['name'].startswith(PREFIX))
    return names == COUNTS


def _find_site(parts):
    if not _counts_match(parts):
        return None
    center = next(p for p in parts if p['name'] == PREFIX + 'A02')
    t = np.asarray(center['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return None
    for site in SITES:
        if np.allclose(t, [*site[2], *site[1]], atol=.005, rtol=0) and _members(parts, site):
            return site
    return None


def _detail_inside(t, suffix, *, center, basis):
    x, z, X, Z = DETAIL_BOUNDS[suffix]
    corners = np.array([(x, z), (x, Z), (X, z), (X, Z)])
    a, b, c, d = t[:4]
    if not .2 < abs(a*d-b*c) < 2.:
        return False
    footprint = corners @ np.array([[a, b], [c, d]]) + t[4:] - center
    local = footprint @ np.linalg.inv(np.array(basis).reshape(2, 2))
    return (np.abs(local[:, 0]).max() < TOWER_HALF_WIDTH and
            np.abs(local[:, 1]).max() < 14.)


def _members(parts, site):
    _, center, basis = site
    matrix = np.array(basis)
    if not all(_member(p, center=center, matrix=matrix) for p in parts):
        return False
    a01 = [np.asarray(p['transform'][:4]) for p in parts if p['name'] == PREFIX+'A01']
    return np.dot(a01[0], a01[1]) < 0


def _member(part, *, center, matrix):
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return False
    suffix = part['name'].removeprefix(PREFIX)
    if not suffix.startswith('A0'):
        return _detail_inside(t, suffix, center=center, basis=matrix)
    if np.linalg.norm(t[4:] - center) > .025:
        return False
    sign = -1 if suffix == 'A01' and np.dot(t[:4], matrix) < 0 else 1
    return np.allclose(t[:4], sign * matrix, atol=.001, rtol=0)


def matches(slug, parts):
    return slug == 'vikendi' and _site(parts) is not None


def _clip(poly, normal, *, center, limit):
    result = []
    prev = poly[-1]
    dprev = limit - np.dot(prev[[0, 2]] - center, normal)
    for cur in poly:
        dcur = limit - np.dot(cur[[0, 2]] - center, normal)
        if (dcur >= 0) != (dprev >= 0):
            result.append(prev + (cur-prev) * (dprev / (dprev-dcur)))
        if dcur >= 0:
            result.append(cur)
        prev, dprev = cur, dcur
    return result


def _triangulate(poly):
    result = []
    for i in range(1, len(poly)-1):
        triangle = np.asarray([poly[0], poly[i], poly[i+1]])
        if np.linalg.norm(np.cross(triangle[1]-triangle[0], triangle[2]-triangle[0])) > 1e-5:
            result.append(triangle)
    return result


def _tower_roof(faces, site):
    center = np.asarray(site[1])
    normal = np.asarray(site[2][:2])
    result = []
    for face in np.asarray(faces, dtype=float):
        poly = _clip(face, normal, center=center, limit=TOWER_HALF_WIDTH)
        if not poly:
            continue
        poly = _clip(poly, -normal, center=center, limit=TOWER_HALF_WIDTH)
        result.extend(_triangulate(poly))
    return np.asarray(result, dtype='<f4').reshape(-1, 3, 3)


def _passage_sides(faces, site):
    center = np.asarray(site[1])
    lateral = np.asarray(site[2][2:])
    result = []
    for face in faces:
        for sign in (-1, 1):
            poly = _clip(face, sign*lateral, center=center, limit=-PASSAGE_HALF_WIDTH)
            result.extend(_triangulate(poly))
    return np.asarray(result, dtype='<f4').reshape(-1, 3, 3)


def _part_height_valid(part, height):
    suffix = part['name'].removeprefix(PREFIX)
    if suffix.startswith('A0'):
        value = part['origin_height_m']
        return np.isfinite(value) and abs(value - height) <= .02
    if suffix in DETAIL_BOUNDS:
        low, high = (-6.2, 3.2) if suffix.endswith('01') else (16., 16.8)
        return low <= part['origin_height_m'] - height <= high
    return True


def _roof_extent_valid(roof, site):
    xy = roof[:, :, [0, 2]].reshape(-1, 2) - site[1]
    local = xy @ np.linalg.inv(np.array(site[2]).reshape(2, 2))
    return not (np.any(np.abs(local) > ROOF_EXTENT) or
                np.any(local.min(axis=0) > (-43., -13.)) or
                np.any(local.max(axis=0) < (43., 13.)))


def _roof_valid(roof, site):
    if roof.ndim != 3 or roof.shape[1:] != (3, 3) or not len(roof):
        return False
    if not np.isfinite(roof).all() or np.max(np.abs(roof[:, :, 1] - (site[0]+17.37))) > .4:
        return False
    return _roof_extent_valid(roof, site)


def _slab_valid(slab, site):
    if slab.ndim != 3 or slab.shape[1:] != (3, 3) or not len(slab):
        return False
    height = slab[:, :, 1] - site[0]
    return np.isfinite(slab).all() and height.min() >= 2.14 and height.max() <= 2.44


def _tower_layers(old, site):
    layers = {name: _tower_roof(faces, site) for name, faces in old.items()}
    layers['slab_1'] = _passage_sides(layers['slab_1'], site)
    return layers


def _clean(faces):
    faces = np.asarray(faces, dtype='<f4').reshape(-1, 3, 3)
    cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
    return faces[np.any(cross != 0, axis=1)]


def _prepare_tower(old, site):
    if not _roof_valid(np.asarray(old['roof_2']), site):
        return None
    if not _slab_valid(np.asarray(old['slab_1']), site):
        return None
    layers = _tower_layers(old, site)
    return layers if len(layers['roof_2']) else None


def build(parts, old, field):
    site = _site(parts)
    if site is None or not old or field is None:
        return None
    try:
        if not all(_part_height_valid(p, site[0]) for p in parts):
            return None
        layers = _prepare_tower(old, site)
        if layers is None:
            return None
        bridge = outer_decks.geometry(parts, field)
        layers['wall_0'] = np.concatenate((layers.get('wall_0', np.empty((0, 3, 3))),
                                           bridge['wall_0'])).astype('<f4')
        layers['deck_0'] = bridge['deck_0']
        return {name: _clean(faces) for name, faces in layers.items()}
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, StopIteration):
        return None

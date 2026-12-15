"""Remove chimney-triggered plates in surveyed Vikendi residence families."""
from collections import Counter

import numpy as np

BODY = 'SM_VK_HS_Residential_02'
CHIMNEY = 'SM_DO_Chimney_01'
CLOSET = 'SM_DO_Closet'
TRIM = 'DO_Roof_Deco02'
TOLERANCE = .03
ACCESS_MARGIN = .65
TRIM_RADIUS = 15.0
PLATE_AREA = (359.0, 362.0)


def _site(parts):
    names = Counter(p.get('name') for p in parts)
    count = names.get(TRIM, 0)
    if count not in (49, 50) or names != Counter({BODY: 1, CHIMNEY: 1, CLOSET: 1, TRIM: count}):
        return None
    chosen = [next(p for p in parts if p['name'] == name)
              for name in (BODY, CHIMNEY, CLOSET)]
    body = np.asarray(chosen[0]['transform'], dtype=float)
    if not _layout(chosen, body):
        return None
    return chosen if _trim(parts, body, count=count) else None


def _layout(chosen, body):
    if body.shape != (6,) or not np.isfinite(body).all():
        return False
    matrix = body[:4].reshape(2, 2)
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.003, rtol=0) or np.linalg.det(matrix) < .997:
        return False
    inverse = np.linalg.inv(matrix)
    return (_placement(chosen[1], body, inverse=inverse, expected=(-1, 0, 0, -1, 8.26, -1.29)) and
            _placement(chosen[2], body, inverse=inverse, expected=(1, 0, 0, 1, 3.50, -1.14)))


def _trim(parts, body, *, count):
    trim = np.asarray([p['transform'] for p in parts if p['name'] == TRIM], dtype=float)
    if trim.shape != (count, 6) or not np.isfinite(trim).all():
        return False
    return np.all(np.linalg.norm(trim[:, 4:] - body[4:], axis=1) < TRIM_RADIUS)


def _placement(part, body, *, inverse, expected):
    transform = np.asarray(part['transform'], dtype=float)
    if transform.shape != (6,) or not np.isfinite(transform).all():
        return False
    relative = np.r_[(transform[:4].reshape(2, 2) @ inverse).ravel(),
                     (transform[4:] - body[4:]) @ inverse]
    return np.allclose(relative, expected, atol=.04, rtol=0)


def matches(slug, parts):
    if slug != 'vikendi':
        return False
    try:
        return _site(parts) is not None
    except (KeyError, TypeError, ValueError):
        return False


def _cuts(body, chimney):
    cuts = [float(s['height_m']) for s in body['sections']]
    chimney_cuts = [float(s['height_m']) for s in chimney['sections']]
    if len(cuts) != 3 or len(chimney_cuts) != 1:
        return None
    base = float(body['origin_height_m'])
    if not np.allclose(np.subtract(cuts, base), (.5, 4, 7), atol=TOLERANCE, rtol=0):
        return None
    if abs(chimney_cuts[0] - base - 9.36) > TOLERANCE:
        return None
    return cuts, chimney_cuts[0]


def _levels(body, chimney, group):
    cuts = _cuts(body, chimney)
    floors = group['storeys']
    if cuts is None or len(floors) != 4:
        return None
    body_cuts, chimney_cut = cuts
    if [s['level'] for s in floors] != [0, 1, 2, 3]:
        return None
    bases = [float(s['base']) for s in floors]
    if not np.allclose(bases[1:], [*body_cuts[1:], chimney_cut], atol=TOLERANCE, rtol=0):
        return None
    if abs(bases[0] - body_cuts[0]) > .1:
        return None
    if [p['name'] for p in floors[3]['parts']] != [CHIMNEY]:
        return None
    return bases


def _safe_access(old, group, bases):
    height = bases[-1]
    doors = [float(d['height_m']) for d in group['doors']]
    if not np.isfinite(doors).all() or any(z > bases[-2] + ACCESS_MARGIN for z in doors):
        return False
    for layer, faces in old.items():
        if layer.split('_', 1)[0] in ('stair', 'balcony', 'deck') and len(faces):
            if not np.isfinite(faces).all() or float(faces[:, :, 1].max()) >= height - ACCESS_MARGIN:
                return False
    return True


def _plate_area(faces):
    cross = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    return float(np.maximum(cross[:, 1], 0).sum() / 2)


def _valid_slabs(old, bases):
    for level, height in enumerate(bases):
        faces = old[f'slab_{level}']
        if not len(faces) or not np.isfinite(faces).all():
            return False
        if abs(float(faces[:, :, 1].max()) - height) > TOLERANCE:
            return False
    return PLATE_AREA[0] <= _plate_area(old['slab_3']) <= PLATE_AREA[1]


def build(parts, old, field, *, group=None):
    if not group or not matches('vikendi', parts):
        return None
    try:
        body, chimney, _ = _site(parts)
        bases = _levels(body, chimney, group)
        if bases is None or not _safe_access(old, group, bases):
            return None
        if not _valid_slabs(old, bases):
            return None
        return {name: faces for name, faces in old.items() if name != 'slab_3'}
    except (KeyError, TypeError, ValueError, IndexError):
        return None

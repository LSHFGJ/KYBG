"""Remove full-building plates inferred from Haven factory beam cuts."""
from collections import Counter

import numpy as np

BODY = 'SM_Heaven_Medium_02'
BEAMS = BODY + '_Beams'
NAMES = Counter({BODY: 1, BEAMS: 1, 'Heaven_SteelCoil_01': 9,
                 'Heaven_SteelStack01': 3, 'SM_DO_Forklift': 1})
SITES = ((543.79, 312.38), (528.98, 227.93), (269.69, 371.40),
         (269.31, 757.21), (405.46, 789.76), (543.31, 98.92))
BODY_BOUNDS = (-16.96, -11.71, -.02, 19.61, 16.91, 16.64)
BEAM_BOUNDS = (-16.51, -11.13, 1.06, 11.40, 16.31, 16.37)
LEVELS = {'slab_3': 9.90, 'slab_4': 12.85}


def _placement(body, beam):
    t = np.asarray(body['transform'], dtype=float)
    b = np.asarray(beam['transform'], dtype=float)
    if t.shape != (6,) or b.shape != (6,) or not np.isfinite([t, b]).all():
        return False
    matrix = t[:4].reshape(2, 2)
    return (np.allclose(t, b, atol=.01, rtol=0)
            and np.allclose(matrix @ matrix.T, np.eye(2), atol=.003, rtol=0)
            and np.linalg.det(matrix) > .99
            and any(np.allclose(t[4:], site, atol=.02, rtol=0) for site in SITES))


def _components(parts):
    body = next(p for p in parts if p['name'] == BODY)
    beam = next(p for p in parts if p['name'] == BEAMS)
    return body, beam


def matches(slug, parts):
    if slug != 'haven' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    try:
        return _placement(*_components(parts))
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _plate(faces, reference, top):
    if (not isinstance(faces, np.ndarray) or faces.shape != (128, 3, 3)
            or not np.isfinite(faces).all() or reference.shape != faces.shape):
        return False
    heights = faces[:, :, 1]
    area = np.abs(np.cross(faces[:, 1] - faces[:, 0],
                           faces[:, 2] - faces[:, 0])[:, 1]).sum() / 4
    return (abs(float(heights.max()) - top) < .04
            and abs(float(heights.min()) - (top - .22)) < .04
            and 890 < area < 940
            and np.allclose(faces[:, :, (0, 2)], reference[:, :, (0, 2)],
                            atol=.01, rtol=0))


def _bounds_match(body, beam):
    return (np.allclose(body['local_bounds_m'], BODY_BOUNDS, atol=.02, rtol=0)
            and np.allclose(beam['local_bounds_m'], BEAM_BOUNDS, atol=.02, rtol=0)
            and not abs(body['origin_height_m'] - beam['origin_height_m']) > .02)


def _plates_match(old, origin):
    reference = old['slab_2']
    if not isinstance(reference, np.ndarray):
        return False
    return all(_plate(old[key], reference, origin + offset)
               for key, offset in LEVELS.items())


def build(parts, old, field):
    if not matches('haven', parts):
        return None
    try:
        body, beam = _components(parts)
        if not _bounds_match(body, beam):
            return None
        if not _plates_match(old, body['origin_height_m']):
            return None
        return {key: value for key, value in old.items() if key not in LEVELS}
    except (KeyError, TypeError, ValueError, StopIteration):
        return None

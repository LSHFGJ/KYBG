"""Remove section-derived false storeys from a Miramar warehouse family."""
from collections import Counter
import numpy as np

PREFIX = 'SM_City_Warehouse_New_01_'
MAIN = tuple(PREFIX + suffix for suffix in
             ('1F_EXT', '1F_INT', '2F_EXT', '2F_INT', 'RF_EXT'))
COUNTS = Counter({**{name: 1 for name in MAIN}, 'Beam_d': 8, 'Column02': 6})
# Heights above the model origin, from the generated section slabs.
FALSE_SLABS = {'slab_2': (280, 9.60), 'slab_3': (252, 11.75)}


def matches(slug, parts):
    if slug != 'miramar' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        transforms = [np.asarray(p['transform'], dtype=float) for p in parts]
        if any(t.shape != (6,) or not np.isfinite(t).all() for t in transforms):
            return False
        main = [t for p, t in zip(parts, transforms) if p['name'] in MAIN]
        matrix = main[0][:4].reshape(2, 2)
        return (np.allclose(matrix @ matrix.T, np.eye(2), atol=.02)
                and all(np.allclose(t, main[0], atol=.03) for t in main[1:]))
    except (KeyError, TypeError, ValueError):
        return False


def _expected_slab(faces, spec, body):
    count, offset = spec
    height = float(body['origin_height_m']) + offset
    transform = np.asarray(body['transform'], dtype=float)
    a = np.asarray(faces)
    if a.shape != (count, 3, 3) or not np.isfinite(a).all():
        return False
    local = (a[:, :, (0, 2)] - transform[4:]) @ np.linalg.inv(transform[:4].reshape(2, 2))
    return (abs(float(a[:, :, 1].max()) - height) < .04
            and float(a[:, :, 1].min()) >= height - .25
            and np.max(np.abs(local[:, :, 0])) < 21
            and np.max(np.abs(local[:, :, 1])) < 18)


def build(parts, old, field):
    if not matches('miramar', parts):
        return None
    body = next(p for p in parts if p['name'] == MAIN[0])
    try:
        origin = float(body['origin_height_m'])
        if not np.isfinite(origin):
            return None
        if any(key not in old or not _expected_slab(old[key], spec, body)
               for key, spec in FALSE_SLABS.items()):
            return None
        return {key: value for key, value in old.items() if key not in FALSE_SLABS}
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

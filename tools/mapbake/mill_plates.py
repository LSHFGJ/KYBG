"""Remove unsupported group-wide plates from one Haven mill family."""

from collections import Counter

import numpy as np


NAMES = Counter({"Heaven_SteelCoil_01": 33, "Heaven_SteelCoil_02": 21,
                 "Heaven_MachineClaw_01": 2, "Heaven_Mill_05": 1,
                 "Heaven_Mill_05_Addon": 1})
ANCHOR = np.array([0.5, 0.866, -0.866, 0.5, 392.26, 634.19])
FALSE_LEVELS = {"slab_1": 19.66, "slab_2": 22.77, "slab_3": 23.87}


def matches(slug, parts):
    if slug != 'haven' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    anchors = [p.get('transform', []) for p in parts
               if p['name'] in ('Heaven_Mill_05', 'Heaven_Mill_05_Addon')]
    return all(len(t) == 6 and np.allclose(t, ANCHOR, atol=0.01, rtol=0)
               for t in anchors)


def build(parts, old, field):
    if not matches('haven', parts):
        return None
    for key, height in FALSE_LEVELS.items():
        tris = old.get(key)
        if (not isinstance(tris, np.ndarray) or tris.ndim != 3
                or tris.shape[1:] != (3, 3) or len(tris) == 0
                or not np.isfinite(tris).all()
                or abs(float(tris[:, :, 1].max()) - height) > 0.03
                or abs(float(tris[:, :, 1].min()) - (height - 0.22)) > 0.03):
            return None
    return {key: value for key, value in old.items() if key not in FALSE_LEVELS}

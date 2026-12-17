"""Recover a thatched roof embedded in a mixed Sanhok roof family."""
from collections import Counter

import numpy as np
import thatched_roofs as thatch

MODULE = thatch.MODULE
HAY = thatch.HAY
END = 'SM_DES_Rural_Small_01_Roof_Module_04'
SIGNATURE = Counter({MODULE: 29, HAY: 2, END: 3})
MAX_RIDGE_DISTANCE = 3.2


def _anchors(parts):
    hay = [p for p in parts if p['name'] == HAY]
    t = np.asarray([p['transform'] for p in hay], dtype=float)
    if t.shape != (2, 6) or not np.isfinite(t).all():
        return None
    lengths = np.linalg.norm(t[:, :2], axis=1)
    if np.any((lengths < .7) | (lengths > 1.2)):
        return None
    axes = t[:, :2] / lengths[:, None]
    if axes[0] @ axes[1] > -.99:
        return None
    delta = t[1, 4:] - t[0, 4:]
    if not 7 < np.linalg.norm(delta) < 12 or abs(delta @ axes[0]) > .4:
        return None
    return t[:, 4:].mean(axis=0), axes[0]


def _split(parts):
    if Counter(p.get('name') for p in parts) != SIGNATURE:
        return None
    anchor = _anchors(parts)
    if anchor is None:
        return None
    center, axis = anchor
    selected = [p for p in parts if p['name'] == HAY]
    for part in parts:
        if part['name'] != MODULE:
            continue
        t = np.asarray(part['transform'], dtype=float)
        if t.shape != (6,) or not np.isfinite(t).all():
            return None
        if abs((t[4:] - center) @ axis) < MAX_RIDGE_DISTANCE:
            selected.append(part)
    if not thatch.matches('sanhok', selected) or thatch._sides(selected) is None:
        return None
    return selected


def matches(slug, parts):
    if slug != 'sanhok':
        return False
    try:
        return _split(parts) is not None
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def build(parts, old, field):
    if any(k.startswith('roof_') and len(v) for k, v in old.items()):
        return None
    try:
        selected = _split(parts)
        if selected is None:
            return None
        result = thatch.build(selected, {}, field)
        return {**old, **result} if result is not None else None
    except (KeyError, TypeError, ValueError, IndexError, np.linalg.LinAlgError):
        return None

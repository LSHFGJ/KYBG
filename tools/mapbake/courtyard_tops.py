"""Restore one isolated Taego palace roof assembly from its placed tiles."""
from collections import Counter

import numpy as np

from tile_roofs import BOUNDS, LONG, _roof


NAMES = Counter({LONG: 4, 'SM_roof_giwa_windboard': 2,
                 'SM_Tiger_Palace_giwa_1F': 6,
                 'SM_Tiger_Palace_giwa_1F_corner': 4,
                 'SM_Tiger_Palace_gongpo_01': 14,
                 'SM_Tiger_roofdeco': 4})


def _roof_frame(transforms):
    matrix = transforms[0, :4].reshape(2, 2)
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.002, rtol=0):
        return None
    if np.linalg.det(matrix) < .99 or not np.allclose(transforms[:, :4], transforms[0, :4], atol=.002, rtol=0):
        return None
    local = (transforms[:, 4:] - transforms[0, 4:]) @ np.linalg.inv(matrix)
    order = np.argsort(local[:, 0])
    if np.max(abs(local[:, 1])) > .03 or not np.allclose(np.diff(local[order, 0]), 4, atol=.03, rtol=0):
        return None
    return transforms[order[0], 4:], matrix


def _roof_layout(roofs):
    transforms = np.asarray([p['transform'] for p in roofs], dtype=float)
    heights = np.asarray([p['origin_height_m'] for p in roofs], dtype=float)
    if transforms.shape != (4, 6) or not np.isfinite(transforms).all():
        return None
    if not np.isfinite(heights).all() or np.ptp(heights) > .03:
        return None
    frame = _roof_frame(transforms)
    if frame is None:
        return None
    if any(not np.allclose(p['local_bounds_m'], BOUNDS, atol=.02, rtol=0) for p in roofs):
        return None
    return *frame, float(heights[0])


def _parts_in_layout(parts, layout):
    origin, matrix, height = layout
    for part in parts:
        transform = np.asarray(part['transform'], dtype=float)
        if transform.shape != (6,) or not np.isfinite(transform).all():
            return False
        pos = (transform[4:] - origin) @ np.linalg.inv(matrix)
        if not (-1 <= pos[0] <= 17 and -8 <= pos[1] <= 8):
            return False
        if not np.isfinite(part['origin_height_m']) or abs(part['origin_height_m'] - height) > 8:
            return False
    return True


def _layout(parts):
    if Counter(p['name'] for p in parts) != NAMES:
        return None
    roofs = [p for p in parts if p['name'] == LONG]
    layout = _roof_layout(roofs)
    if layout is None or not _parts_in_layout(parts, layout):
        return None
    return layout


def matches(slug, parts):
    try:
        return slug == 'taego' and _layout(parts) is not None
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def build(parts, old, field):
    try:
        layout = _layout(parts)
        if layout is None or any(k.startswith('roof_') and len(v) for k, v in old.items()):
            return None
        if not old or any(not np.isfinite(v).all() for v in old.values()):
            return None
        return {**old, 'roof_0': _roof(*layout)}
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

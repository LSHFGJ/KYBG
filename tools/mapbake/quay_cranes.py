"""Open the reviewed Taego dock cranes while retaining their original bases."""
from collections import Counter
import math

import numpy as np
from shapely.errors import GEOSException
import east_quay
from forms import Mesh

BASE, TOP = east_quay.BASE, east_quay.TOP
# Complete identities: the top may rotate independently, or have a shifted pivot.
PAIRS = [
    ((0, -1, 1, 0, 5292.5, 1336.04), (0, 1, -1, 0, 5292.5, 1336.04), 2.91, 2.91),
    ((0, 1, -1, 0, 6244.8, 1360.76), (-.5736, .8192, -.8192, -.5736, 6244.8, 1360.76), 2.58, 2.58),
]

FOOT_X, FOOT_Z = 2.05, 5.8
MAX_FOOT_DROP = 1.5


def _identity(parts):
    try:
        rows = []
        for part in parts:
            t = part['transform']
            if len(t) != 6 or not all(math.isfinite(v) for v in t):
                return None
            rows.append((part['name'], tuple(round(v, 4) for v in t)))
        return Counter(rows)
    except (KeyError, TypeError, ValueError):
        return None


def _pair(parts):
    identity = _identity(parts)
    for base, top, bh, th in PAIRS:
        if identity == Counter(((BASE, base), (TOP, top))):
            return bh, th
    return None


def matches(slug, parts):
    return slug == 'taego' and _pair(parts) is not None


def _valid(parts, heights):
    try:
        for part in parts:
            name = part['name']
            origin = part['origin_height_m']
            expected = heights[0 if name == BASE else 1]
            if not math.isfinite(origin) or abs(origin - expected) > .01:
                return False
            if not np.allclose(part['local_bounds_m'], east_quay.BOUNDS[name], atol=.01, rtol=0):
                return False
            limits = np.array(east_quay.BOUNDS[name])[[2, 5]] + origin
            if not np.allclose(part['vertical_bounds_m'], limits, atol=.02, rtol=0):
                return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _old_valid(old, origin):
    if not isinstance(old, dict):
        return False
    for name in ('wall_0', 'slab_0'):
        faces = np.asarray(old[name])
        if faces.ndim != 3 or faces.shape[1:] != (3, 3) or not len(faces):
            return False
        if not np.isfinite(faces).all():
            return False
    bottom = float(np.min(old['wall_0'][:, :, 1]))
    return abs(bottom - (origin - .15)) < .05


def _feet(base, field):
    mesh = Mesh(base)
    low = base['local_bounds_m'][2]
    origin = base['origin_height_m']
    for x in (-FOOT_X, FOOT_X):
        for z in (-FOOT_Z, FOOT_Z):
            east, _, south = mesh.world([(x, low, z)])[0]
            ground = float(field.sample(east, south))
            drop = origin + low - ground
            if not math.isfinite(drop) or not -.1 <= drop <= MAX_FOOT_DROP:
                raise ValueError('unverified foot elevation')
            mesh.beam((x, ground-origin-.05, z), (x, low+.3, z), .32)
    return mesh.faces('wall_0')


def _faces_valid(faces):
    if not np.isfinite(faces).all():
        return False
    cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
    return not np.any(np.linalg.norm(cross, axis=1) <= 1e-6)


def build(parts, old, field):
    heights = _pair(parts)
    if heights is None or not _valid(parts, heights):
        return None
    try:
        if not _old_valid(old, heights[0]):
            return None
        base = next(p for p in parts if p['name'] == BASE)
        top = next(p for p in parts if p['name'] == TOP)
        faces = np.concatenate([_feet(base, field), east_quay._crane_frame(base),
                                east_quay._crane_frame(top), east_quay._counterweight(top),
                                east_quay._crane_joint(base, top)]).astype('<f4')
        return {'wall_0': faces} if _faces_valid(faces) else None
    except (KeyError, TypeError, ValueError, IndexError, AttributeError, StopIteration, GEOSException):
        return None

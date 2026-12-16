"""Keep the fire escape while removing its inferred sixth building floor."""
from collections import Counter

import numpy as np
from shapely.geometry import MultiPoint, Polygon
from shapely.ops import unary_union

from engine.solids import footprint
from forms import prism

BODIES = tuple('SM_MIR_City_Commercial_02_5S_' + x for x in ('1F', '2F', '3F'))
STAIR = 'Desert_FireEscape_01_'
ROOF = 'Ex_Roof01'
LEVELS = ((.5,), (3.5, 7.5), (10.5, 14.5))
STAIR_LEVELS = ((7.18, 10.18), (10.68, 13.68), (14.18, 17.18))
SLAB_TOPS = (.5, 3.5, 7.5, 10.68, 14.5, 17.18)


def _transforms(parts, names):
    arrays = [np.asarray(p['transform'], dtype=float) for p in parts if p['name'] in names]
    if not arrays or any(a.shape != (6,) or not np.isfinite(a).all() for a in arrays):
        return False
    return all(np.allclose(a, arrays[0], atol=.03, rtol=0) for a in arrays[1:])


def _counts_ok(parts):
    counts = Counter(p['name'] for p in parts)
    return (all(counts[name] == 1 for name in BODIES) and counts[STAIR] == 3
            and not (set(counts) - set(BODIES) - {STAIR, ROOF}) and counts[ROOF] <= 1)


def matches(slug, parts):
    if slug != 'miramar':
        return False
    try:
        if not _counts_ok(parts) or not _transforms(parts, BODIES):
            return False
        if not _transforms(parts, (STAIR,)):
            return False
        matrix = np.asarray(next(p for p in parts if p['name'] == BODIES[0])['transform'][:4]).reshape(2, 2)
        return bool(np.allclose(matrix @ matrix.T, np.eye(2), atol=.02))
    except (KeyError, TypeError, ValueError, StopIteration):
        return False


def _sections(part, origin, expected):
    heights = sorted(float(s['height_m']) - origin for s in part['sections'])
    return len(heights) == len(expected) and np.allclose(heights, expected, atol=.03, rtol=0)


def _bodies(parts):
    bodies = [next(p for p in parts if p['name'] == name) for name in BODIES]
    origin = float(bodies[0]['origin_height_m'])
    if not np.isfinite(origin) or any(abs(float(p['origin_height_m']) - origin) > .03 for p in bodies):
        return None
    if any(not _sections(p, origin, levels) for p, levels in zip(bodies, LEVELS)):
        return None
    return bodies, origin


def _sources(parts):
    body = _bodies(parts)
    if body is None:
        return None
    bodies, origin = body
    stairs = sorted((p for p in parts if p['name'] == STAIR), key=lambda p: p['origin_height_m'])
    if any(not _sections(p, origin, levels) for p, levels in zip(stairs, STAIR_LEVELS)):
        return None
    return bodies, stairs, origin


def _slab(faces, height):
    a = np.asarray(faces)
    if a.ndim != 3 or a.shape[1:] != (3, 3) or not len(a) or not np.isfinite(a).all():
        return None
    if abs(float(a[:, :, 1].max()) - height) > .04:
        return None
    if abs(float(a[:, :, 1].min()) - (height - .22)) > .04:
        return None
    if not np.all(np.minimum(abs(a[:, :, 1] - height), abs(a[:, :, 1] - height + .22)) < .04):
        return None
    cap = a[np.all(abs(a[:, :, 1] - height) < .04, axis=1)]
    return unary_union([Polygon(t[:, (0, 2)]) for t in cap if Polygon(t[:, (0, 2)]).area > 1e-7])


def _plans(bodies, stairs, slab):
    building = unary_union([footprint(p) for p in bodies])
    escape = unary_union([footprint(p) for p in stairs])
    if not (350 < building.area < 410 and 20 < escape.area < 28):
        return None
    if building.intersection(escape).area > 1:
        return None
    if slab.symmetric_difference(building.union(escape)).area > 3:
        return None
    return slab.intersection(escape)


def _supported_faces(faces, removed, height):
    a = np.asarray(faces)
    if a.ndim != 3 or a.shape[1:] != (3, 3) or not np.isfinite(a).all():
        return True
    if not len(a):
        return False
    near = abs(a[:, :, 1] - height) < .04
    upright = a[np.any(near, axis=1) & (a[:, :, 1].max(axis=1) > height + .04)]
    points = upright[abs(upright[:, :, 1] - height) < .04][:, (0, 2)]
    if len(points) and removed.intersects(MultiPoint(points)):
        return True
    flat = a[np.all(near, axis=1)]
    return any(Polygon(t[:, (0, 2)]).intersection(removed).area > .001 for t in flat)


def _protected(old, removed, height):
    roles = ('wall_', 'stair_', 'stairs_', 'balcony_', 'roof_')
    return any(_supported_faces(faces, removed, height)
               for key, faces in old.items() if key.startswith(roles))


def _slab_plans(old, origin):
    plans = [_slab(old[f'slab_{i}'], origin + z) for i, z in enumerate(SLAB_TOPS)]
    if any(p is None or p.is_empty for p in plans):
        return None
    if plans[5].symmetric_difference(plans[4]).area > .1:
        return None
    return plans


def _replacement(parts, old):
    sources = _sources(parts)
    if sources is None:
        return None
    bodies, stairs, origin = sources
    plans = _slab_plans(old, origin)
    if plans is None:
        return None
    escape = _plans(bodies, stairs, plans[5])
    if escape is None or escape.area < 19:
        return None
    removed = plans[5].difference(escape.buffer(.001))
    if _protected(old, removed, origin + 17.18):
        return None
    result = prism(escape, bottom=origin + 16.96, top=origin + 17.18)
    return {**old, 'slab_5': result} if len(result) else None


def build(parts, old, field):
    if not matches('miramar', parts):
        return None
    try:
        return _replacement(parts, old)
    except (KeyError, TypeError, ValueError, StopIteration, IndexError):
        return None

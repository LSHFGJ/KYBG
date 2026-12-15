"""Restore paired Sanhok bungalow roofs using their structural layout."""
from collections import Counter

import numpy as np
from engine.normalize import instance_record
from forms import Mesh

M03 = 'SM_DES_Rural_Small_01_Roof_Module_03'
M04 = 'SM_DES_Rural_Small_01_Roof_Module_04'
PILLAR = 'SM_DES_Rural_RoofPillar_01'
WALL = 'SM_DES_Rural_WallPillar_02'
CORE_SIGNATURE = Counter({M03: 40, M04: 11, PILLAR: 15})
SIGNATURE = CORE_SIGNATURE + Counter({WALL: 6})
ROW_OFFSETS = [0., 1.49, 3.03, 4.52, 5.84]
ROW_HEIGHTS = [0., .99, 2.07, 3.10, 3.97]
RIDGE_EXTENSION_RATIO = .13
ROOF_END_OVERHANG = 5.04


def _axis(t):
    if t.shape != (40, 6) or not np.isfinite(t).all():
        return None
    lengths = np.linalg.norm(t[:, :2], axis=1)
    if np.any((lengths < .9) | (lengths > 1.15)):
        return None
    axes = t[:, :2] / lengths[:, None]
    u = axes.mean(axis=0)
    u /= np.linalg.norm(u)
    if not np.isfinite(u).all() or np.min(axes @ u) < .999:
        return None
    return u


def _frame(parts):
    names = Counter(p.get('name') for p in parts)
    if names not in (SIGNATURE, CORE_SIGNATURE):
        return None
    try:
        t = np.asarray([p['transform'] for p in parts if p['name'] == M03], dtype=float)
        u = _axis(t)
        if u is None:
            return None
        return t[:, 4:].mean(axis=0), u, np.array([-u[1], u[0]])
    except (KeyError, ValueError, TypeError, IndexError, FloatingPointError):
        return None


def _points(parts, name, frame, *, heights):
    center, u, v = frame
    try:
        group = [p for p in parts if p['name'] == name]
        pos = np.asarray([p['transform'][4:6] for p in group], dtype=float) - center
        xy = np.column_stack((pos @ u, pos @ v))
        if not heights:
            return xy
        base = min(p['origin_height_m'] for p in parts if p['name'] == M03)
        return np.column_stack((xy, [p['origin_height_m'] - base for p in group]))
    except (KeyError, ValueError, TypeError):
        return None


def _orientation(t, name, frame):
    _, u, v = frame
    first, second = t[:, :2], t[:, 2:]
    lengths = np.linalg.norm(first, axis=1) * np.linalg.norm(second, axis=1)
    if not np.isfinite(t).all() or np.any(lengths < .1):
        return False
    if np.any(np.abs(np.sum(first * second, axis=1)) / lengths > .02):
        return False
    direction = first / np.linalg.norm(first, axis=1)[:, None]
    if name in (M03, M04):
        return bool(np.all(direction @ u > .999))
    if name == PILLAR:
        return bool(np.all(np.abs(direction @ v) > .999))
    return bool(np.all(np.maximum(np.abs(direction @ u), np.abs(direction @ v)) > .999))


def _orientations(parts, frame):
    try:
        return all(_orientation(np.asarray([p['transform'][:4] for p in parts
                   if p['name'] == name]), name, frame) for name in {p['name'] for p in parts})
    except (KeyError, ValueError, TypeError):
        return False


def _rows(points):
    if points is None or not np.isfinite(points).all():
        return None
    rows = points[np.argsort(points[:, 0])].reshape(5, 8, -1)
    xs = np.mean(rows[:, :, 0], axis=1)
    if not np.allclose(xs - xs[0], ROW_OFFSETS, atol=.10, rtol=0):
        return None
    if np.any(np.ptp(rows[:, :, 0], axis=1) > .10):
        return None
    gaps = np.diff(np.sort(rows[:, :, 1], axis=1), axis=1)
    if np.any((gaps < 2.75) | (gaps > 4.55)):
        return None
    if np.any((np.sum(gaps, axis=1) < 20.5) | (np.sum(gaps, axis=1) > 23.5)):
        return None
    if points.shape[1] == 3:
        if np.max(np.abs(rows[:, :, 2] - np.asarray(ROW_HEIGHTS)[:, None])) > .08:
            return None
    return xs


def _sheet_check(points, xs):
    if points is None or not np.isfinite(points).all():
        return False
    if np.any((points[:, 0] < xs[0] - .15) | (points[:, 0] > xs[-1] + .15)):
        return False
    if np.ptp(points[:, 0]) < 5.4 or np.ptp(points[:, 1]) < 19:
        return False
    if points.shape[1] == 3:
        residual = points[:, 2] - (.68 * (points[:, 0] - xs[0]) + .15)
        return bool(np.max(np.abs(residual)) < .18)
    return True


def _pillars(points, xs):
    if points is None or not np.isfinite(points).all():
        return False
    groups = points[np.argsort(points[:, 0])].reshape(5, 3, -1)
    if np.any(np.ptp(groups[:, :, 0], axis=1) > .1):
        return False
    gaps = np.diff(np.sort(groups[:, :, 1], axis=1), axis=1)
    if np.any(np.abs(gaps - 8.88) > .15):
        return False
    x = np.mean(groups[:, :, 0], axis=1)
    if np.any((np.diff(x) < .6) | (np.diff(x) > 1.8)):
        return False
    if points.shape[1] == 3:
        residual = points[:, 2] - .68 * (points[:, 0] - xs[0])
        return bool(np.max(np.abs(residual)) < .25)
    return True


def _wall_pattern(points, xs):
    if points is None or not np.isfinite(points).all():
        return None
    x, z = points[:, 0], points[:, 1]
    if np.ptp(x) < .12 and abs(np.mean(x) - xs[0] - .75) < .15:
        centers = np.mean(np.sort(z).reshape(3, 2), axis=1)
        if np.allclose(centers, [-7.59, -1.57, 10.34], atol=.25):
            return 1
    if np.allclose(np.sort(x), np.repeat([xs[0]+.74, xs[0]+1.29, xs[-1]+.75], 2), atol=.15):
        if abs(np.min(z)+1.58) < .25 and abs(np.max(z)-10.39) < .25:
            if np.sum(np.abs(z - 4.81) < .25) == 4:
                return 0
    return None


def _height_wall(points, pattern):
    if points.shape[1] < 3:
        return True
    levels = np.sort(points[:, 2])
    if pattern == 0:
        return bool(np.allclose(levels, [-1.18, -1.18, -.17, -.17, .16, .16], atol=.09))
    return bool(np.allclose(levels, [-.17, -.17, -.14, .15, .16, .17], atol=.09))


def _pillar_pattern(points, xs):
    rows = points[np.argsort(points[:, 0])].reshape(5, 3, -1)
    across = np.mean(rows[:, :, 0], axis=1) - xs[0]
    along = np.mean(points[:, 1])
    first = [0., .70, 1.40, 3.01, 4.54]
    second = [0., .65, 2.16, 3.75, 4.47]
    if np.allclose(across, first, atol=.15) and abs(along + 4.49) < .15:
        return 0
    if np.allclose(across, second, atol=.15) and abs(along - 1.75) < .15:
        return 1
    return None


def _pattern(parts, heights):
    frame = _frame(parts)
    if frame is None or not _orientations(parts, frame):
        return None
    xs = _rows(_points(parts, M03, frame, heights=heights))
    if xs is None:
        return None
    if not _sheet_check(_points(parts, M04, frame, heights=heights), xs):
        return None
    pillar = _points(parts, PILLAR, frame, heights=heights)
    if not _pillars(pillar, xs):
        return None
    pattern = _pillar_pattern(pillar, xs)
    if pattern is None or len(parts) == 66:
        return pattern
    wall = _points(parts, WALL, frame, heights=heights)
    if _wall_pattern(wall, xs) != pattern or not _height_wall(wall, pattern):
        return None
    return pattern


def matches(slug, parts):
    return slug == 'sanhok' and _pattern(parts, False) is not None


def _ridge(parts, pattern):
    frame = _frame(parts)
    center, u, v = frame
    xs = _rows(_points(parts, M03, frame, heights=False))
    pillar = _points(parts, PILLAR, frame, heights=False)
    across = xs[-1] + (xs[-1] - xs[0]) * RIDGE_EXTENSION_RATIO
    along = np.mean(pillar[:, 1]) + (3.13 if pattern == 0 else -3.10)
    return center + across * u + along * v


def _pair(a, b):
    if a['pattern'] == b['pattern']:
        return False
    ua, ub = _frame(a['parts'])[1], _frame(b['parts'])[1]
    if np.dot(ua, ub) > -.999 or np.linalg.norm(a['ridge'] - b['ridge']) > .12:
        return False
    return abs(a['base'] - b['base']) < .06


def _candidate(snapshot, rows, family):
    if len(family) not in (66, 72):
        return None
    try:
        names = Counter(snapshot.models[rows[u][0]]['name'] for u in family)
        if names not in (SIGNATURE, CORE_SIGNATURE):
            return None
        parts = [instance_record(rows[u], snapshot.models[rows[u][0]], key=u) for u in family]
        pattern = _pattern(parts, True)
        if pattern is None:
            return None
        base = min(p['origin_height_m'] for p in parts if p['name'] == M03)
        return {'uids': frozenset(family), 'parts': parts, 'pattern': pattern,
                'base': base, 'ridge': _ridge(parts, pattern)}
    except (KeyError, TypeError, ValueError):
        return None


def _candidates(snapshot):
    for owner, job in snapshot.jobs.items():
        rows = dict(job.get('instances', []))
        for family in job.get('families', []):
            candidate = _candidate(snapshot, rows, family)
            if candidate is not None:
                yield {'owner': owner, **candidate}


def collect(snapshot):
    if snapshot.slug != 'sanhok':
        return
    candidates = list(_candidates(snapshot))
    for i, a in enumerate(candidates):
        peers = [j for j, b in enumerate(candidates) if i != j and _pair(a, b)]
        if len(peers) != 1:
            continue
        j = peers[0]
        if sum(_pair(candidates[j], other) for k, other in enumerate(candidates) if j != k) == 1:
            yield a['owner'], a['uids']


def _other_layers(old):
    return {k: v for k, v in old.items() if not k.startswith('roof_')}


def _eave(modules, ridge, axis, *, run, rise):
    # Lowest row pivots stop inside the last sheet. Follow the existing
    # slope to the surveyed edge without moving the shared ridge.
    sheets = [loop for part in modules for loop in part.get('outlines', ())]
    if not sheets:
        return run, 0.
    width = ((ridge - np.vstack(sheets)) @ axis).max()
    if not .7 < width - run < 1.:
        return run, 0.
    return width, rise * (1 - width / run)


def build(parts, old, field):
    pattern = _pattern(parts, True)
    if pattern is None:
        return None
    if len(parts) == 72 and not any(k.startswith('roof_') and len(v) for k, v in old.items()):
        return None
    frame = _frame(parts)
    _, u, v = frame
    ridge = _ridge(parts, pattern)
    xs = _rows(_points(parts, M03, frame, heights=False))
    width = (xs[-1] - xs[0]) * (1 + RIDGE_EXTENSION_RATIO)
    modules = [p for p in parts if p['name'] == M03]
    base = min(p['origin_height_m'] for p in modules)
    peak = max(p['origin_height_m'] for p in modules) - base + .24
    width, edge = _eave(modules, ridge, u, run=width, rise=peak)
    points = _points(parts, M03, frame, heights=False)
    rows = points[np.argsort(points[:, 0])].reshape(5, 8, 2)
    length = (np.median(np.ptp(rows[:, :, 1], axis=1)) + ROOF_END_OVERHANG) / 2
    mesh = Mesh({'transform': [*u, *v, *ridge], 'origin_height_m': base})
    mesh.panel([(-width, edge-.06, -length), (0, peak-.06, -length),
                (0, peak-.06, length), (-width, edge-.06, length)], .06, role='roof')
    result = _other_layers(old)
    result['roof_0'] = mesh.faces('roof_0')
    return result

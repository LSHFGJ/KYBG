"""Replace the verified Sanhok bungalow's distorted grouped roof."""
from collections import Counter

import numpy as np
from forms import Mesh

MODULE = 'SM_DES_Rural_Small_01_Roof_Module_03'
END = 'SM_DES_Rural_Small_01_Roof_Module_04'
PILLAR = 'SM_DES_Rural_RoofPillar_01'
LEFT = 'HM_DES_HS_Small_03_Beam_L'
RIGHT = 'HM_DES_HS_Small_03_Beam_R'
SIGNATURE = Counter({MODULE: 68, END: 30, PILLAR: 46, LEFT: 2, RIGHT: 2})
ROOF_TOP = .12
THICKNESS = .08
PURLIN_BOUNDS = (0, -.05, -.05, 8.8, .05, .05)
PURLIN_WIDTH = .1
ROOF_CLEARANCE = .14
EDGE_INSET = .06
MAX_OVERHANG = .5


def matches(slug, parts):
    if slug != 'sanhok' or Counter(p.get('name') for p in parts) != SIGNATURE:
        return False
    try:
        return all(np.asarray(p['transform'], dtype=float).shape == (6,)
                   and np.isfinite(np.asarray(p['transform'], dtype=float)).all()
                   for p in parts)
    except (KeyError, TypeError, ValueError):
        return False


def _frame(parts):
    left = np.array([p['transform'][4:] for p in parts if p['name'] == LEFT], dtype=float)
    right = np.array([p['transform'][4:] for p in parts if p['name'] == RIGHT], dtype=float)
    if min(np.linalg.norm(right-left, axis=1).max(),
           np.linalg.norm(right[::-1]-left, axis=1).max()) > .15:
        return None
    axis = left[1] - left[0]
    length = np.linalg.norm(axis)
    if not 21.9 < length < 22.5:
        return None
    axis /= length
    return left.mean(axis=0), axis, np.array([-axis[1], axis[0]])


def _slope(panels, frame):
    origin, _, across = frame
    pivots = np.array([p['transform'][4:] for p in panels], dtype=float)
    heights = np.array([p['origin_height_m'] for p in panels], dtype=float)
    lateral = (pivots-origin) @ across
    if not np.isfinite(heights).all() or not (lateral.min() < -4 and lateral.max() > 4):
        return None
    slope, ridge = np.polyfit(abs(lateral), heights, 1)
    if not -.95 < slope < -.75 or np.max(abs(heights - (ridge+slope*abs(lateral)))) > .15:
        return None
    return slope, ridge + ROOF_TOP


def _bounds(panels, frame):
    origin, axis, across = frame
    outline = np.vstack([np.asarray(r, dtype=float) for p in panels for r in p['outlines']])
    if outline.ndim != 2 or outline.shape[1] != 2 or not np.isfinite(outline).all():
        return None
    along = (outline-origin) @ axis
    cross = (outline-origin) @ across
    bounds = (along.min(), along.max(), cross.min(), cross.max())
    if not 24 < np.ptp(along) < 29 or not 10 < np.ptp(cross) < 13:
        return None
    if not bounds[2] < -4 or not bounds[3] > 4:
        return None
    return bounds


def _fit(parts, frame):
    panels = [p for p in parts if p['name'] == MODULE]
    slope = _slope(panels, frame)
    bounds = _bounds(panels, frame)
    if slope is None or bounds is None:
        return None
    return bounds, *slope


def _roof(frame, fit):
    origin, axis, across = frame
    (start, end, low, high), slope, ridge = fit
    mesh = Mesh({'transform': [1, 0, 0, 1, *origin], 'origin_height_m': 0})
    def point(x, z):
        pos = axis*x + across*z
        return (pos[0], ridge + slope*abs(z) - THICKNESS, pos[1])
    for edge in (low, high):
        mesh.panel([point(start, 0), point(end, 0), point(end, edge), point(start, edge)], THICKNESS)
    return mesh.faces('roof_0')


def _clip(ends, bounds):
    start, end, low, high = bounds
    lower = np.array([start, low])
    upper = np.array([end, high])
    if np.maximum(lower - ends, ends - upper).max() > MAX_OVERHANG:
        return None
    lower += EDGE_INSET
    upper -= EDGE_INSET
    shift = (np.where(ends.max(axis=0) < lower, lower - ends.min(axis=0), 0.) +
             np.where(ends.min(axis=0) > upper, upper - ends.max(axis=0), 0.))
    if abs(shift).max() > EDGE_INSET:
        return None
    ends = ends + shift
    delta = ends[1] - ends[0]
    parallel = abs(delta) < 1e-8
    if np.any(parallel & ((ends[0] < lower) | (ends[0] > upper))):
        return None
    safe = np.where(parallel, 1., delta)
    a, b = (lower - ends[0]) / safe, (upper - ends[0]) / safe
    first = max(0., float(np.where(parallel, -np.inf, np.minimum(a, b)).max()))
    last = min(1., float(np.where(parallel, np.inf, np.maximum(a, b)).min()))
    if last <= first:
        return None
    return np.array([ends[0] + first*delta, ends[0] + last*delta])


def _purlin_points(part, frame, fit):
    if not np.allclose(part['local_bounds_m'], PURLIN_BOUNDS, atol=.001):
        return None
    origin, axis, across = frame
    bounds, slope, ridge = fit
    world = Mesh(part).world([(0, 0, 0), (PURLIN_BOUNDS[3], 0, 0)])
    if not np.isfinite(world).all():
        return None
    relative = world[:, (0, 2)] - origin
    ends = np.column_stack((relative @ axis, relative @ across))
    height = ridge + slope * abs(ends[:, 1])
    if abs(world[0, 1] - height[0]) > .35:
        return None
    clipped = _clip(ends, bounds)
    if clipped is None or np.linalg.norm(clipped[1] - clipped[0]) < .1:
        return None
    return clipped


def _purlin(mesh, ends, frame, *, fit):
    _, axis, across = frame
    _, slope, ridge = fit
    points = [ends[0]]
    if ends[0, 1] * ends[1, 1] < 0:
        t = -ends[0, 1] / (ends[1, 1] - ends[0, 1])
        points.append(ends[0] + t * (ends[1] - ends[0]))
    points.append(ends[1])
    for a, b in zip(points, points[1:]):
        if np.linalg.norm(b-a) < .1:
            continue
        def point(p):
            xy = axis*p[0] + across*p[1]
            return xy[0], ridge + slope*abs(p[1]) - ROOF_CLEARANCE, xy[1]
        mesh.beam(point(a), point(b), PURLIN_WIDTH, role='roof')


def _purlins(parts, frame, fit):
    mesh = Mesh({'transform': [1, 0, 0, 1, *frame[0]], 'origin_height_m': 0})
    for part in parts:
        if part['name'] != PILLAR:
            continue
        ends = _purlin_points(part, frame, fit)
        if ends is None:
            return None
        _purlin(mesh, ends, frame, fit=fit)
    return mesh.faces('roof_0')


def build(parts, old, field):
    if not matches('sanhok', parts):
        return None
    try:
        frame = _frame(parts)
        fit = _fit(parts, frame) if frame is not None else None
        if fit is None:
            return None
        purlins = _purlins(parts, frame, fit)
        if purlins is None:
            return None
        return {**{k: v for k, v in old.items() if not k.startswith('roof_')},
                'roof_0': np.concatenate((_roof(frame, fit), purlins))}
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

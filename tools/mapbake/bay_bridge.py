"""Join Rondo's southern cable bridge to the existing transverse road."""
from collections import Counter

import numpy as np

from city_spans import BOUNDS as ROAD_BOUNDS, DEPTH, EDGE, END, HALF_WIDTH, NARROW_WIDTH, SPAN
from forms import Mesh
from survey import heights


WALK = "SM_NE_DownTown_Bridge_01_"
START, MID, FINISH = (WALK + suffix for suffix in ("Start", "Mid", "End"))
COUNTS = {SPAN: 8, END: 2, EDGE: 2, START: 8, MID: 158, FINISH: 8}
BOUNDS = {**ROAD_BOUNDS, START: [-3., -1.51, -.5, 0., 1.51, 1.04],
          MID: [0., -1.51, -.5, 3., 1.51, 1.04], FINISH: [0., -1.51, -.5, 3., 1.51, 1.04]}
ORIGIN = np.array([7012.02, 5913.54])
DELTA = np.array([6956.37, 6248.85])-ORIGIN
LENGTH = np.linalg.norm(DELTA)
FRAME = np.array([DELTA, (-DELTA[1], DELTA[0])])/LENGTH
# This independently baked road belongs to the adjacent cell in both views.
SPLINE = np.array([[6976.93, 6237.64], [6918.31, 6227.29],
                   [6914.2, 6250.59], [6972.82, 6260.93]])
LEVEL = 5.1
SURFACE = .12
RAMP = 36.15
SPLINE_TOP = 5.2
JOIN = .04
WALK_HEIGHT = .23


def _section(part):
    t = np.asarray(part["transform"], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        raise ValueError("invalid waterfront placement")
    x, z = (t[4:]-ORIGIN) @ FRAME.T
    basis = t[:4].reshape(2, 2) @ FRAME.T
    stretch = basis[0, 0]
    expected = np.diag([stretch, np.sign(stretch)])
    if not .995 < abs(stretch) < 1.055 or np.max(abs(basis-expected)) > .003:
        raise ValueError("misaligned bridge component")
    lo, _, _, hi, _, _ = BOUNDS[part["name"]]
    a, b = sorted((x+stretch*lo, x+stretch*hi))
    return a, b, z


def _continuous(intervals, *, tolerance):
    return all(abs(a-d) < tolerance for (_, d), (a, _) in zip(intervals, intervals[1:]))


def _carriageway(pieces):
    edges = sorted((a, b) for name, a, b, _ in pieces if name == EDGE)
    road = sorted((a, b) for name, a, b, _ in pieces if name != EDGE)
    return (all(abs(z) < .15 for _, _, _, z in pieces)
            and np.allclose(edges, [(-RAMP, 0.), (LENGTH, LENGTH+RAMP)], atol=.12)
            and abs(road[0][0]) < .12 and abs(road[-1][1]-LENGTH) < .12
            and _continuous(road, tolerance=.2))


def _walks(parts):
    rows = [(p["name"], *_section(p)) for p in parts]
    if not _carriageway([row for row in rows if row[0] in (EDGE, SPAN, END)]):
        raise ValueError("misplaced waterfront road")
    sides = [r for r in rows if r[0] in (START, MID, FINISH)]
    for sign in (-1., 1.):
        strips = sorted((a, b, z) for _, a, b, z in sides if sign*z > 0.)
        if len(strips) != 87 or any(abs(z*sign-10) > .2 for _, _, z in strips):
            raise ValueError("misplaced walkway")
        intervals = np.array(strips)[:, :2]
        gaps = intervals[1:, 0] - intervals[:-1, 1]
        split = np.flatnonzero(gaps > .05)+1
        if list(split) != [23, 47, 65] or np.min(gaps) < -.05:
            raise ValueError("unexpected walkway joints")
        for run in np.split(strips, split):
            yield run[0, 0], run[-1, 1], run[:, 2].mean()


def matches(parts):
    if Counter(p["name"] for p in parts) != COUNTS:
        return False
    try:
        return len(list(_walks(parts))) == 8
    except (ValueError, KeyError, TypeError):
        return False


def _cross_section(side):
    # Intersect each longitudinal line with both oblique edges.
    points = (SPLINE-ORIGIN) @ FRAME.T
    return tuple(np.interp(side, row[:, 1], row[:, 0]) for row in (points[:2], points[3:1:-1]))


def crosses(faces):
    points = []
    for side in (-13., -8., 0., 8., 13.):
        start, end = _cross_section(side)
        points.extend((x, side) for x in np.linspace(start+.02, end-.02, 25))
    samples = np.asarray(points) @ FRAME + ORIGIN
    return bool(np.all(abs(heights(faces, samples)-SPLINE_TOP) < .03))


def _bank(mesh, field, x):
    offsets = (-NARROW_WIDTH, -8., 0., 8., NARROW_WIDTH)
    points = mesh.world([(x, 0, z) for z in offsets])
    ground = np.array([field.sample(e, s) for e, _, s in points])
    if not np.isfinite(ground).all() or np.max(abs(ground-2.4)) > .55:
        raise ValueError("changed bank")
    return [(x, h-LEVEL-DEPTH, z) for h, z in zip(ground, offsets)]


def _road(mesh, field):
    offsets = (-HALF_WIDTH, -8., 0., 8., HALF_WIDTH)
    first = [(0., SURFACE-DEPTH, z) for z in offsets]
    near = [(_cross_section(z)[0]+JOIN, SURFACE-DEPTH, z) for z in offsets]
    far = [(_cross_section(z)[1]-JOIN, SURFACE-DEPTH, z) for z in offsets]
    # There is no new deck inside the retained 23.66 m wide intersection.
    rows = [(_bank(mesh, field, -RAMP), first), (first, near),
            (far, _bank(mesh, field, LENGTH+RAMP))]
    for left, right in rows:
        for i in range(len(left)-1):
            mesh.panel([left[i], right[i], right[i+1], left[i+1]], DEPTH, role="deck")
    for side in (-HALF_WIDTH, HALF_WIDTH-.7):
        mesh.box((0., -3.01, side), (_cross_section(side)[0], -.62, side+.7))


def _walkway(mesh, start, *, end, z):
    # The last curb overruns the oblique cross street. Stop at its nearer corner.
    end = min(end, _cross_section(z-1.51)[0], _cross_section(z+1.51)[0])
    if end <= start:
        return
    mesh.box((start, .10, z-1.51), (end, WALK_HEIGHT, z+1.51), role="deck")
    outer = z + np.sign(z)*1.4
    mesh.box((start, WALK_HEIGHT, outer-.08), (end, 1.04, outer+.08))


def _surveyed(parts, field):
    for p in parts:
        if abs(p["origin_height_m"]-LEVEL) > .03:
            return False
        if not np.allclose(p["local_bounds_m"], BOUNDS[p["name"]], atol=.03, rtol=0):
            return False
    points = ORIGIN + np.arange(0., LENGTH, 5.)[:, None]*FRAME[0]
    surface = np.array([field.sample(x, z, raw=True) for x, z in points])
    return np.mean(abs(surface-LEVEL-SURFACE) < .35) > .65


def build(parts, field):
    if not matches(parts) or not _surveyed(parts, field):
        return None
    mesh = Mesh(dict(transform=[*FRAME.ravel(), *ORIGIN], origin_height_m=LEVEL))
    try:
        _road(mesh, field)
    except ValueError:
        return None
    for start, end, z in _walks(parts):
        _walkway(mesh, start, end=end, z=z)
    return {k: mesh.faces(k) for k in mesh.layers}

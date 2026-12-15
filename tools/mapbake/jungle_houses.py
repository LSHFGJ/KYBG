"""Fit two tiers to the measured sheet placements on Sanhok's rural houses."""
from collections import Counter
from dataclasses import dataclass

import numpy as np
from engine.normalize import instance_record
from shapely import box, polygons, union_all
from shapely.geometry import Point

from forms import Mesh, prism
from survey import heights

PREFIX = "SM_DES_HS_Rural_Medium_01_"
BASE = PREFIX + "Base"
SHEETS = Counter({PREFIX + "Roof_Sheet_0" + n: k for n, k in zip("123", (16, 17, 27))})
POST = "SM_DES_Rural_WallPillar_01"
BEAM = "SM_DES_Rural_WallPillar_02"
DIVIDE = 3.7
THICKNESS = .12
EXTENT = 11.6
# Sheet pitch is measured from its pivot. Use the bounds for the outer edge only.
MAX_DEVIATION = .16
MIN_CLEARANCE = 2.5


def _placements(snapshot):
    names = {BASE, POST, BEAM, *SHEETS}
    for key, job in sorted(snapshot.jobs.items()):
        for uid, row in job.get("instances", []):
            model = snapshot.models[row[0]]
            if model["name"] in names:
                yield key, instance_record(row, model, key=uid)


def _relative(base, points):
    frame = Mesh(base)
    return (points - frame.origin) @ np.linalg.inv(frame.basis)


def _components(parts, local):
    nearby = np.all(abs(local[:, ::2]) < EXTENT, axis=1)
    sheets, posts, beams = [], [], []
    for i in np.flatnonzero(nearby):
        item = parts[i]
        if item["name"] in SHEETS:
            sheets.append(item)
        if item["name"] == BEAM:
            beams.append(item)
        if item["name"] == POST and abs(local[i, 1]-.5) < .1:
            posts.append(item)
    # A nearby house, duplicate placement or missing panel invalidates the fit.
    if len(posts) == 22 and len(beams) == 116 and Counter(p["name"] for p in sheets) == SHEETS:
        return sheets + posts + beams
    return []


def collect(snapshot):
    if snapshot.slug != "sanhok":
        return
    placed = list(_placements(snapshot))
    parts = [p for _, p in placed]
    points = np.asarray([Mesh(p).origin for p in parts])
    for key, base in placed:
        if base["name"] != BASE:
            continue
        matrix = Mesh(base).basis
        if not np.allclose(matrix @ matrix.T, np.eye(3), atol=.004):
            continue
        components = _components(parts, _relative(base, points))
        if components:
            yield key, [base, *components]


@dataclass
class Tier:
    ridge: float
    slope: float
    plan: object

    def top(self, x):
        return self.ridge - self.slope * np.abs(x)


def _fit(points, bounds, *, upper):
    count = 42 if upper else 18
    if len(points) != count or not np.isfinite(points).all():
        return None
    x, y, _ = points.T
    design = np.column_stack((np.ones(len(x)), -np.abs(x)))
    coeff = np.linalg.lstsq(design, y, rcond=None)[0]
    peak = 10.95 if upper else 9.96
    if abs(coeff[0]-peak) > .25 or not .6 < coeff[1] < .75:
        return None
    if np.max(abs(design @ coeff-y)) > MAX_DEVIATION:
        return None
    low, high = np.min(bounds, 0), np.max(bounds, 0)
    if upper:
        high[2] = DIVIDE
    else:
        low[2] = DIVIDE
    return Tier(*coeff, box(*low[::2], *high[::2]))


def _bounds(part):
    x, z, _, east, south, _ = part["local_bounds_m"]
    corners = [(a, 0, b) for a in (x, east) for b in (z, south)]
    return Mesh(part).world(corners)


def _tiers(base, sheets):
    pivots = _relative(base, np.array([Mesh(p).origin for p in sheets]))
    corners = _relative(base, np.array([_bounds(p) for p in sheets]))
    for upper in (True, False):
        mask = (pivots[:, 2] < DIVIDE) == upper
        yield _fit(pivots[mask], corners[mask].reshape(-1, 3), upper=upper)


def _damage(frame, tiers, field):
    # Use the raw surface only as a veto. Interpolation at a damaged edge is
    # noisy, whereas a multi-metre depression cannot be an intact sheet.
    x, z = np.meshgrid(np.arange(-10.5, 11), np.arange(-9.5, 10))
    points = frame.world(np.stack((x, x*0, z), axis=-1))
    raw = field.sample(points[:, :, 0], points[:, :, 2], raw=True) - frame.origin[1]
    delta = raw - np.where(z < DIVIDE, tiers[0].top(x), tiers[1].top(x))
    if not np.isfinite(delta).all() or np.mean(np.abs(delta) < 1.5) < .5:
        return None
    # Only carve the repeated opening on the upper west slope. An isolated
    # depression at an eave may simply be the neighbouring ground pixel.
    west = (x < 0) & (x > -7) & (z >= -7) & (z < 0)
    missing = west & (delta < -MIN_CLEARANCE)
    x, z = x[missing], z[missing]
    if len(x) < 5:
        return None
    hole = union_all(box(x-.5, z-.5, x+.5, z+.5))
    return hole.convex_hull.simplify(.25)


def _nearby(base, layers):
    origin = Mesh(base).origin[::2]
    for name, faces in layers.items():
        if not name.startswith(("wall_", "roof_", "slab_")):
            continue
        xy = faces[:, :, ::2]
        inside = (xy.max(1) >= origin-16) & (xy.min(1) <= origin+16)
        if np.any(inside.all(1)):
            yield name, _relative(base, faces[inside.all(1)])


def _coverage(existing, tiers):
    pieces = []
    for name, faces in existing:
        if not name.startswith("roof_"):
            continue
        x, y, z = faces.mean(1).T
        expected = np.where(z < DIVIDE, tiers[0].top(x), tiers[1].top(x))
        near = faces[np.abs(y-expected) < .6]
        pieces.extend(p for p in polygons(near[:, :, ::2]) if p.area > .001)
    return union_all(pieces)


def _joint(frame, tiers):
    # A short vertical return closes the step between the two ridges.
    high, low = tiers
    left, _, right, _ = low.plan.bounds
    for start, end in ((left, 0), (0, right)):
        bottom = [(x, low.top(x)-.08, z) for x, z in
                  [(start, DIVIDE-.04), (end, DIVIDE-.04),
                   (end, DIVIDE+.04), (start, DIVIDE+.04)]]
        frame.panel(bottom, high.ridge-low.ridge)
    return frame.faces("roof_0")


def _roof(frame, tiers, exclude):
    layers = [_joint(frame, tiers)]
    # Split at the ridge before triangulation so no face cuts through the peak.
    for tier in tiers:
        for x in (-12, 0):
            half = tier.plan.intersection(box(x, -12, x+12, 12))
            plan = half.difference(exclude, grid_size=.005)
            faces = prism(plan, bottom=-THICKNESS, top=0)
            faces[:, :, 1] += tier.top(faces[:, :, 0])
            layers.append(frame.world(faces))
    roof = np.concatenate(layers).astype("<f4")
    a, b, c = roof.transpose(1, 0, 2)
    return roof[np.any(np.cross(b-a, c-a) != 0, axis=1)]


def _supports(parts, existing, *, frame, tiers, damage):
    points = np.asarray([Mesh(p).origin for p in parts[1:] if p["name"] == POST])
    positions = _relative(parts[0], points)[:, ::2]
    # Use the base's existing platform, never grow columns out of empty space.
    pads = [f[f[:, :, 1].max(1) < .8] for _, f in existing]
    if not pads:
        return False
    ground = heights(np.concatenate(pads), positions)
    if np.sum(abs(ground-.5) < .2) < 8:
        return False
    walls = [f for name, f in existing if name.startswith("wall_")]
    tops = heights(np.concatenate(walls), positions) if walls else ground
    for (x, z), floor, old in zip(positions, ground, tops):
        if abs(floor-.5) > .2 or damage.covers(Point(x, z)):
            continue
        y = tiers[int(z >= DIVIDE)].top(x) - THICKNESS/2
        if old < y-.15:
            frame.box((x-.15, floor-.02, z-.15), (x+.15, y, z+.15))
    return True


def _beams(parts, frame, tiers):
    # The high beams were represented as full storeys. Retain the placed
    # horizontal ties, with their original length, direction and elevation.
    for part in parts:
        if part["name"] != BEAM:
            continue
        y = part["origin_height_m"] - frame.origin[1]
        if not 4.15 <= y <= 4.55:
            continue
        beam = Mesh(part)
        end = part["local_bounds_m"][3]
        a, b = _relative(parts[0], beam.world([[0, 0, 0], [end, 0, 0]]))
        limit = min(tiers[int(p[2] >= DIVIDE)].top(p[0]) for p in (a, b))
        if limit > y-.02:
            frame.beam(a, b, .16)


def survey(parts, field):
    base = parts[0]
    tiers = list(_tiers(base, [p for p in parts if p["name"] in SHEETS]))
    if not all(tiers):
        return None
    damage = _damage(Mesh(base), tiers, field)
    return None if damage is None else (tiers, damage)


def restore(parts, layers, field, *, measured=None):
    geometry = measured or survey(parts, field)
    if geometry is None:
        return None
    tiers, damage = geometry
    base = parts[0]
    frame = Mesh(base)
    existing = list(_nearby(base, layers))
    covered = _coverage(existing, tiers)
    if covered.area > .55 * sum(t.plan.area for t in tiers):
        return None
    if not _supports(parts, existing, frame=frame, tiers=tiers, damage=damage):
        return None
    _beams(parts, frame, tiers)
    result = {"roof_0": _roof(frame, tiers, damage.union(covered))}
    if frame.layers.get("wall_0"):
        result["wall_0"] = frame.faces("wall_0")
    return result

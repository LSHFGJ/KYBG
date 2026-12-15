"""Compare local projections to surface heights across tile boundaries.

The height field often records the peak over an entire sloped roof. Use
agreement with the placed peak to select samples, never to infer roof pitch.
"""
from dataclasses import dataclass

import numpy as np
from shapely import contains_xy, get_coordinates, prepare, union_all
from shapely.geometry import Polygon

from engine.paths import parse_path
from highpoints import SurfaceIndex


MIN_AREA = 24.
MIN_WIDTH = 2.5
MIN_HEIGHT = .8
MIN_CELLS = 5
MAX_SIDE = 256
MAX_PEAK_ERROR = 1.
MIN_RELIEF = 1.8
MIN_SUPPORT = .40
MIN_AFFECTED = .40
MIN_UNCOVERED = .55
HEIGHT_ERROR = 2.5
MIN_DETERMINANT = .10
MAX_DECK_OFFSET = 1.
MIN_DECK_COVER = .08
COMPANIONS = ("support", "pilla", "railing", "fence", "edge", "sidewalk", "stair",
              "abutment", "crane", "truss", "cable", "beam", "catwalk", "deco")


@dataclass
class Plan:
    shape: object
    peak: float
    low: float
    crossing: bool


def _region(path):
    # Even-odd fill within each facet. Different facets may overlap.
    result = Polygon()
    for ring in parse_path(path):
        if len(ring) >= 4 and ring[0] == ring[-1]:
            result = result.symmetric_difference(Polygon(ring).buffer(0))
    return result


def _crossing(name):
    name = name.lower()
    return "bridge" in name and not any(n in name for n in COMPANIONS)


def projection(model):
    crossing = _crossing(model["name"])
    x, z, low, east, south, peak = model["bbox"]
    if min(east-x, south-z) < MIN_WIDTH or (east-x)*(south-z) < MIN_AREA:
        return None
    if peak-low < MIN_HEIGHT and not crossing:
        return None
    shape = union_all([_region(path) for path, _ in model.get("roof") or []])
    if crossing and shape.area < MIN_AREA:
        shape = _region(model.get("outline"))
    if shape.area < MIN_AREA:
        return None
    prepare(shape)
    return Plan(shape, peak, low, crossing)


def _extent(points, field):
    pixels = (points-np.asarray(field.origin))/field.step-.5
    c, r = np.maximum(0, np.ceil(pixels.min(axis=0))).astype(int)
    limit = np.subtract(field.surface.shape[::-1], 1)
    last, bottom = np.minimum(limit, np.floor(pixels.max(axis=0))).astype(int)
    if last < c or bottom < r or max(last-c, bottom-r) >= MAX_SIDE:
        return None
    return np.mgrid[r:bottom+1, c:last+1]


def measure(row, plan, field, *, minimum=MIN_CELLS):
    """Return source cell centres inside the transformed, possibly mirrored, outline."""
    a, b, c, d, x, z = row[1:7]
    det = a*d-b*c
    if not np.isfinite(row[1:8]).all() or abs(det) < MIN_DETERMINANT:
        return None
    corners = get_coordinates(plan.shape) @ [[a, b], [c, d]] + [x, z]
    grid = _extent(corners, field)
    if grid is None:
        return None
    rows, cols = grid
    dx = field.origin[0]+(cols+.5)*field.step-x
    dz = field.origin[1]+(rows+.5)*field.step-z
    inside = contains_xy(plan.shape, (d*dx-c*dz)/det, (-b*dx+a*dz)/det)
    if np.count_nonzero(inside) < minimum:
        return None
    return rows[inside], cols[inside]


def _profile(points, signed, step):
    r, c = points
    labels = np.full(signed.shape, "=", dtype="S1")
    labels[signed > HEIGHT_ERROR] = b"+"
    labels[signed < -HEIGHT_ERROR] = b"-"
    labels[~np.isfinite(signed)] = b"x"
    grid = np.full((np.ptp(r)+1, np.ptp(c)+1), b".", dtype="S1")
    grid[r-r.min(), c-c.min()] = labels
    return dict(width=grid.shape[1], height=grid.shape[0], step=step,
                cells=grid.tobytes().decode("ascii"))


def _height_issue(delta, roofs):
    count = len(delta)
    high = np.count_nonzero(delta > HEIGHT_ERROR)
    if high >= count * MIN_AFFECTED:
        return "surface high", high, "structural surface above the reference"
    missing = np.count_nonzero(~np.isfinite(delta))
    if missing >= count * MIN_AFFECTED:
        return "surface gap", missing, "no structural surface"
    low = np.count_nonzero(delta < -HEIGHT_ERROR)
    # A pitched cap may be several metres below a flat DSM plateau.
    if low >= count * MIN_AFFECTED and np.isfinite(roofs).mean() < 1-MIN_UNCOVERED:
        return "surface low", low, "low or absent structural surface with limited roof coverage"
    return None


def _loc(points, field):
    r, c = points
    x, z = np.asarray(field.origin) + (np.array([c.mean(), r.mean()])+.5)*field.step
    return dict(x=round(float(x), 1), z=round(float(z), 1))


def _crossing_lead(points, field, limits, *, decks):
    low, high = limits
    cells, heights = decks.query(points)
    covered = (heights >= low-MAX_DECK_OFFSET) & (heights <= high+MAX_DECK_OFFSET)
    # Another span overhead must neither mask this deck nor count as a hit.
    count = len(np.unique(cells[covered]))
    if count >= len(points[0]) * MIN_DECK_COVER:
        return None
    reason = f"Only {count} of {len(points[0])} projected cells intersect a local deck within the component height range."
    return dict(kind="deck coverage", reason=reason, **_loc(points, field))


def _probe(placement, field, scan, *, decks):
    row, plan = placement
    points = measure(row, plan, field)
    if points is None:
        return None
    peak = row[7]+plan.peak
    if plan.crossing:
        limits = row[7]+plan.low, peak
        lead = _crossing_lead(points, field, limits, decks=decks)
        return len(points[0]), lead
    reference = field.surface[points]
    valid = (abs(reference-peak) <= MAX_PEAK_ERROR) & (reference-field.heights[points] >= MIN_RELIEF)
    if valid.sum() < MIN_CELLS or valid.mean() < MIN_SUPPORT:
        return None
    used = tuple(axis[valid] for axis in points)
    delta = scan.top[used]-reference[valid]
    issue = _height_issue(delta, scan.roofs[used])
    if not issue:
        return len(delta), None
    kind, affected, detail = issue
    area = round(affected*field.step**2, 1)
    reason = f"{affected} of {len(delta)} sampled cells ({area:g} m²) show {detail}."
    return len(delta), dict(kind=kind, area_m2=area, reason=reason, **_loc(used, field),
                            profile=_profile(used, delta, field.step))


def inspect_surfaces(snapshot, scan):
    field = getattr(snapshot.field, "field", snapshot.field)
    decks = SurfaceIndex(scan.top.shape, scan.decks)
    plans = {key: projection(m) for key, m in snapshot.models.items()}
    checked, cells, findings = 0, 0, []
    for key, job in sorted(snapshot.jobs.items()):
        for uid, row in job.get("instances", []):
            plan = plans[row[0]]
            if plan is None:
                continue
            result = _probe((row, plan), field, scan, decks=decks)
            if result is None:
                continue
            count, lead = result
            checked += 1
            cells += count
            if lead:
                name = snapshot.models[row[0]]["name"]
                findings.append(dict(tile=key, uid=uid, model=name, status="review", **lead))
    findings.sort(key=lambda item: -item.get("area_m2", 0))
    return dict(checked=checked, cells=cells, leads=findings)

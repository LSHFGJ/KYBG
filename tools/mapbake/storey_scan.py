"""Identify broad interior slabs unsupported by the placed building's cuts.

A cut is a horizontal survey section, not a guaranteed walkable floor. Report
candidates for review and never remove geometry based on a sample alone.
"""
import math
import re

import numpy as np
from shapely import prepare

from projections import Plan, _loc, _region, measure, projection


# A typical slab is 22 cm deep. Collapse both faces before counting a level.
SAME_PLATE_M = .45
CUT_TOLERANCE_M = .9
TOP_CLEARANCE_M = 1.2
MIN_AREA_M2 = 60.
MIN_HEIGHT_M = 4.
MIN_FRACTION = .65
MIN_SAMPLES = 12
SAME_PIVOT_M = .10
SAME_FRAME = .03
STOREY = re.compile(r"(?:^|_)(?:[0-9]+F|F[0-9]+|INT|EXT|Inside|Interior|Exterior)(?:_|$)", re.I)


class Slabs:
    """Sparse index over all tile owners, preserving negative and stacked heights."""
    def __init__(self, scan):
        self.shape = scan.top.shape
        if not scan.slabs:
            self.cells = np.empty(0, dtype=np.int64)
            self.heights = np.empty(0)
            return
        cells, heights = (np.concatenate(chunks) for chunks in zip(*scan.slabs))
        order = cells.argsort()
        self.cells = cells[order]
        self.heights = heights[order]

    def query(self, points):
        pixels = np.ravel_multi_index(points, self.shape)
        first = np.searchsorted(self.cells, pixels)
        counts = np.searchsorted(self.cells, pixels, side="right") - first
        starts = np.cumsum(counts) - counts
        indices = np.repeat(first - starts, counts) + np.arange(counts.sum())
        return self.cells[indices], self.heights[indices]


def _plan(model):
    if model.get("kind") != "building" or not model.get("floors"):
        return None
    _, _, low, _, _, high = model["bbox"]
    if high - low < MIN_HEIGHT_M:
        return None
    plan = projection(model)
    if plan and not plan.crossing and plan.shape.area >= MIN_AREA_M2:
        return plan
    if plan or not model.get("outline"):
        return None
    shape = _region(model["outline"])
    if shape.area < MIN_AREA_M2:
        return None
    prepare(shape)
    return Plan(shape, high, low, False)


def _levels(index, points, bounds):
    low, high = bounds
    cells, heights = index.query(points)
    keep = (heights >= low - CUT_TOLERANCE_M) & (heights < high - TOP_CLEARANCE_M)
    order = np.flatnonzero(keep)[heights[keep].argsort()]
    if not len(order):
        return
    ordered = heights[order]
    # Adjacent owners can contribute the same plate. Each cell votes once.
    boundaries = 1 + np.flatnonzero(np.diff(ordered) > SAME_PLATE_M)
    for group in np.split(order, boundaries):
        covered = len(np.unique(cells[group]))
        if covered >= len(points[0]) * MIN_FRACTION:
            yield float(heights[group[-1]]), covered


def _lead(levels, cuts, points, *, field):
    unseen = [(h, n) for h, n in levels if np.min(abs(cuts-h)) > CUT_TOLERANCE_M]
    if not unseen:
        return None
    area = max(n for _, n in unseen)*field.step**2
    plates = [round(v, 2) for v, _ in levels]
    missing = [round(v, 2) for v, _ in unseen]
    reason = (f"Broad slab tops at {plates} m. No nearby cut on aligned parts at {missing} m. "
              f"Review shared parts and intermediate floors. Largest unmatched area {area:g} m².")
    status = "review"
    if missing == plates[:1]:
        reason = "Only the lowest plate differs. It may be the foundation. " + reason
        status = "context"
    return dict(plates_m=plates, unmatched_m=missing, cuts_m=np.round(cuts, 2).tolist(),
                area_m2=float(area), reason=reason,
                status=status, **_loc(points, field))


def _aligned(job, models):
    """Use co-located storey sections. Shelves and adjacent houses do not qualify."""
    rows = dict(job.get("instances", ()))
    result = {}
    for family in job.get("families", ()):
        peers = []
        for uid in family:
            row = rows[uid]
            model = models[row[0]]
            if model.get("kind") == "building" or STOREY.search(model["name"]):
                peers.append(row)
        result.update(dict.fromkeys(family, peers))
    return result


def _cuts(row, peers, models):
    heights = set()
    for other in [row, *peers]:
        if math.dist(row[5:8], other[5:8]) > SAME_PIVOT_M:
            continue
        if math.dist(row[1:5], other[1:5]) > SAME_FRAME:
            continue
        cuts = models[other[0]].get("floors") or ()
        heights.update(other[7]+cut["z"] for cut in cuts)
    return np.array(sorted(heights))


def inspect_plates(snapshot, scan):
    field = getattr(snapshot.field, "field", snapshot.field)
    plans = {k: _plan(m) for k, m in snapshot.models.items()}
    index = Slabs(scan)
    count, findings = 0, []
    for key, job in sorted(snapshot.jobs.items()):
        aligned = _aligned(job, snapshot.models)
        for uid, row in job.get("instances", ()):
            plan = plans[row[0]]
            if plan is None:
                continue
            points = measure(row, plan, field)
            if points is None or len(points[0]) < MIN_SAMPLES:
                continue
            count += 1
            model = snapshot.models[row[0]]
            levels = list(_levels(index, points, (row[7]+plan.low, row[7]+plan.peak)))
            if len(levels) <= len({f["z"] for f in model["floors"]}):
                continue
            cuts = _cuts(row, aligned.get(uid, ()), snapshot.models)
            lead = _lead(levels, cuts, points, field=field)
            if lead:
                findings.append(dict(lead, tile=key, uid=uid, model=model["name"],
                                     kind="floor coverage"))
    findings.sort(key=lambda item: -item["area_m2"])
    return dict(checked=count, leads=findings)

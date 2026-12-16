"""Audit modular roofs whose separate sheets are too small for body probes."""
import re
from collections import Counter

import numpy as np
from shapely import prepare

import dock_caps
from projections import HEIGHT_ERROR, MAX_SIDE, MIN_RELIEF, Plan, _loc, _profile, _region, measure

# The panel pivot can be near the lower edge of a pitched sheet. Require both
# its local height and the surface grid to stand above the published result.
PIVOT_ERROR_M = 1.5
MAX_THICKNESS_M = .8
MIN_SHEET_M2 = .6
MIN_GAP_M2 = 24.
ADJACENT_RISE_M = 3.
DETAIL = re.compile(r"beam|cap|deco|door|frame|ladder|pillar|rail|ridge|stick|support|trim|window", re.I)


def _sheet(model):
    name = model["name"]
    if model.get("kind") not in ("structure", "roof") or "roof" not in name.lower() or DETAIL.search(name):
        return None
    low, high = model["bbox"][2::3]
    if not model.get("outline") or high-low >= MAX_THICKNESS_M:
        return None
    shape = _region(model["outline"])
    if shape.area < MIN_SHEET_M2:
        return None
    prepare(shape)
    return Plan(shape, high, low, False)


def _project(record, field, cells):
    identity, row, plan = record
    points = measure(row, plan, field, minimum=1)
    if points is None:
        return False
    level = row[7]+plan.peak
    reference = field.surface[points]
    valid = (np.abs(reference-level) <= PIVOT_ERROR_M) & (reference-field.heights[points] >= MIN_RELIEF)
    for r, c in zip(points[0][valid], points[1][valid]):
        cell = (int(r), int(c))
        if cell not in cells or cells[cell][0] < level:
            cells[cell] = level, identity
    return bool(valid.any())


def _adjacent(cell, level, missing):
    r, c = cell
    for near in ((r-1, c), (r+1, c), (r, c-1), (r, c+1)):
        if near in missing and abs(level - missing[near][0]) <= ADJACENT_RISE_M:
            yield near


def _patches(missing):
    """Merge edge neighbours even when their placements have different owners."""
    while missing:
        seed, value = missing.popitem()
        patch = {seed: value}
        queue = [seed]
        while queue:
            cell = queue.pop()
            for near in _adjacent(cell, patch[cell][0], missing):
                patch[near] = missing.pop(near)
                queue.append(near)
        yield patch


def _finding(patch, field, top):
    points = tuple(np.asarray(list(patch)).T)
    delta = top[points] - field.surface[points]
    tile, uid, model = Counter(identity for _, identity in patch.values()).most_common(1)[0][0]
    area = round(len(patch)*field.step**2, 1)
    reason = (f"{len(patch)} neighbouring grid cells ({area:g} m²) lie below both the placed roof "
              "sheets and the sampled surface. Check the roof pitch and possible damage.")
    row = dict(tile=tile, uid=uid, model=model, kind="sheet coverage", status="review",
               area_m2=area, reason=reason, **_loc(points, field))
    if max(np.ptp(axis) for axis in points) < MAX_SIDE:
        row["profile"] = _profile(points, delta, field.step)
    return row


def projected_sheets(snapshot):
    """Return the contributing placement at each sampled cell before comparing the mesh."""
    field = getattr(snapshot.field, "field", snapshot.field)
    plans = {k: _sheet(m) for k, m in snapshot.models.items()}
    cells, checked = {}, 0
    for key, job in sorted(snapshot.jobs.items()):
        for uid, row in job.get("instances", ()):
            plan = plans[row[0]]
            if plan is not None:
                identity = key, uid, snapshot.models[row[0]]["name"]
                checked += _project((identity, row, plan), field, cells)
    return cells, checked


def inspect_sheets(snapshot, scan):
    field = getattr(snapshot.field, "field", snapshot.field)
    cells, checked = projected_sheets(snapshot)
    missing = {p: entry for p, entry in cells.items()
               if scan.top[p] < min(field.surface[p], entry[0]) - HEIGHT_ERROR}
    leads = [_finding(patch, field, scan.top) for patch in _patches(missing)
             if len(patch)*field.step**2 >= MIN_GAP_M2]
    leads.sort(key=lambda row: -row["area_m2"])
    dock_caps.annotate(snapshot, leads)
    return dict(checked=checked, cells=len(cells), leads=leads)

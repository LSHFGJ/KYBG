"""Find replay flags inside the footprints of outstanding map review findings.

Read-only. Run in the map bake environment with matching review and mapaudit
JSON files. Results on stdout use zero-based indices in the two input reports.
Only horizontal overlap is tested. A match does not establish a missing surface
or identify the object supporting the player. Checkpoints and reports must describe
the same map revision. Boundary hits are included only for door objects.
"""
import argparse
from collections import defaultdict
from functools import cache
import json
import math
from pathlib import Path

import numpy as np
from shapely import STRtree, Point, union_all
from shapely.affinity import affine_transform

from projections import _region
from roof_sheets import projected_sheets
from snapshot import Snapshot, families


CENTRE_ROUNDING_M = .05 + 1e-6


def _number(value):
    if type(value) not in (float, int) or not math.isfinite(value):
        raise ValueError("expected finite measurement")
    return value


def _label(value, allowed):
    if value not in allowed:
        raise ValueError("unexpected audit label")
    return value


def _measurement(record, keys):
    if not isinstance(record, dict):
        raise ValueError("invalid measurement")
    return {k: _number(record[k]) for k in keys}


def _event(point, area, indices):
    index, offset = indices
    east, up, south = point["east_up_south_m"]
    result = dict(area_index=index, point_index=offset, placements=[],
                  reason=_label(area["reason"], ("above_surface", "below_surface", "no_support")),
                  source=_label(point["source"], ("position", "interaction", "door")),
                  match_ms=_number(point["match_ms"]),
                  east_up_south_m=[_number(east), _number(up), _number(south)])
    if "actor_type" in point:
        result["actor_type"] = _label(point["actor_type"], ("user", "user_ai"))
    if "surface" in point:
        result["surface"] = _measurement(point["surface"], ("role", "floor", "height_m", "residual_m"))
    if "overhead" in point:
        result["overhead"] = _measurement(point["overhead"], ("role", "floor", "clearance_m"))
    return result


def _observations(audit):
    events = [_event(point, area, (i, j)) for i, area in enumerate(audit["review_areas"])
              for j, point in enumerate(area["observations"])]
    if len(events) != audit["flagged_observations"]:
        raise ValueError("inconsistent observation count")
    if len(audit["coverage_gaps"]) != audit["uncovered_observations"]:
        raise ValueError("inconsistent coverage gap count")
    return events


def _sheets(lead, cells, field):
    """Recover patch members from the original surface grid, including other owners."""
    profile = lead.get("profile")
    if not profile:
        return set()
    step = profile["step"]
    mask = np.frombuffer(profile["cells"].encode("ascii"), dtype="S1")
    r, c = np.where(mask.reshape(profile["height"], profile["width"]) != b".")
    if not len(r) or field.step != step:
        raise ValueError("invalid sheet profile")
    # _loc stores the mean of the occupied cell centres to the nearest 0.1 m.
    mean = (np.array([lead["x"], lead["z"]])-field.origin)/step-.5
    origin = mean-[c.mean(), r.mean()]
    col, row = np.rint(origin).astype(int)
    if np.max(np.abs(origin-[col, row]))*step > CENTRE_ROUNDING_M:
        raise ValueError("sheet patch is off the source grid")
    members = {cells[i, j][1][:2] for i, j in zip(r+row, c+col)}
    if (lead["tile"], lead["uid"]) not in members:
        raise ValueError("sheet patch anchor differs from checkpoint")
    return members


def _targets(snapshot, findings):
    grouped = defaultdict(lambda: defaultdict(list))

    @cache
    def groups(tile):
        return _groups(snapshot, snapshot.jobs[tile])

    @cache
    def sheets():
        return projected_sheets(snapshot)[0]

    for i, finding in findings.items():
        tile, uid = finding["tile"], finding["uid"]
        if finding["kind"] == "sheet coverage":
            field = getattr(snapshot.field, "field", snapshot.field)
            members = _sheets(finding, sheets(), field)
        elif finding["kind"] == "family":
            members = [(tile, key) for key in groups(tile).get(uid, ())]
        else:
            members = [(tile, uid)]
        for owner, key in members:
            grouped[owner][key].append(i)
    return grouped


def _groups(snapshot, job):
    # A family UID is only its first key in lexical order.
    groups = {}
    for parts, _ in families(job, snapshot.models, snapshot.slug):
        keys = sorted(part["key"] for part in parts)
        groups[keys[0]] = keys
    return groups


def _members(snapshot, findings):
    for tile, refs in sorted(_targets(snapshot, findings).items()):
        rows = dict(snapshot.jobs[tile].get("instances", ()))
        for uid, indices in sorted(refs.items()):
            if uid in rows:
                yield tile, uid, rows[uid], indices


def _shape(model):
    # Use the union of independently filled facets. Never fill the bounding box.
    facets = [_region(path) for path, _ in model.get("roof") or []]
    return union_all([_region(model.get("outline")), *facets])


def _placed(row, shape):
    a, b, c, d, x, z = row[1:7]
    if shape.is_empty or not all(map(math.isfinite, row[1:8])):
        return None
    # A small determinant can describe a uniformly scaled building.
    if np.linalg.matrix_rank([[a, b], [c, d]]) < 2:
        return None
    return affine_transform(shape, [a, c, b, d, x, z])


def _local(row, xyz):
    a, b, c, d, x, z = row[1:7]
    dx, dz = xyz[0]-x, xyz[2]-z
    det = a*d-b*c
    return [round((d*dx-c*dz)/det, 3), round((a*dz-b*dx)/det, 3)]


def _match(snapshot, findings, events):
    tree = STRtree([Point(p["east_up_south_m"][::2]) for p in events])
    shapes = {}
    checked = set()
    for tile, uid, row, indices in _members(snapshot, findings):
        ident = row[0]
        model = snapshot.models[ident]
        if ident not in shapes:
            shapes[ident] = _shape(model)
        shape = _placed(row, shapes[ident])
        if shape is None:
            continue
        checked.update(indices)
        low, top = model["bbox"][2::3]
        member = dict(uid=uid, tile=tile, model=model["name"], finding_indices=indices,
                      kinds=sorted({findings[i]["kind"] for i in indices}),
                      source_span_m=[row[7]+low, row[7]+top])
        for index in tree.query(shape, predicate="covers"):
            event = events[index]
            edge = not shape.contains(tree.geometries[index])
            if edge and event["source"] != "door":
                continue
            local = _local(row, event["east_up_south_m"])
            event["placements"].append(dict(member, local_xz_m=local, on_boundary=edge))
    return checked


def _repeated(matches):
    instances, events = defaultdict(set), defaultdict(set)
    for i, point in enumerate(matches):
        for part in point["placements"]:
            instances[part["model"]].add(part["uid"])
            events[part["model"]].add(i)
    repeated = [dict(model=name, placements=len(keys), observations=len(events[name]))
                for name, keys in instances.items() if len(keys) > 1]
    return sorted(repeated, key=lambda r: (-r["placements"], r["model"]))


def _summary(matches, areas):
    placements = {r["uid"] for p in matches for r in p["placements"]}
    involved = {p["area_index"] for p in matches}
    cells = {(areas[i]["west_m"], areas[i]["north_m"]) for i in involved}
    return dict(matched_cells=len(cells), matched_areas=len(involved), matched_observations=len(matches),
                matched_placements=len(placements), repeated_models=_repeated(matches))


def correlate(snapshot, review, audit):
    """Count each flag once, even across multiple levels, kinds or owners."""
    if snapshot.slug != review["slug"] or snapshot.slug != audit["map"]:
        raise ValueError("map names differ")
    if len(snapshot.jobs) != review["tiles"]:
        raise ValueError("review tile count differs from checkpoint")
    events = _observations(audit)
    leads = {i: f for i, f in enumerate(review["findings"]) if f["status"] == "review"}
    checked = _match(snapshot, leads, events)
    matches = [p for p in events if p["placements"]]
    return dict(map=snapshot.slug, variant=_label(audit["variant"], ("exact_zstd", "zstd", "exact", "packed")),
                scope="Horizontal overlaps only. Review the measured levels and nearby structures.",
                player_reference_m=_number(audit["player_reference_m"]),
                review_findings=len(leads), unprojected_findings=sorted(leads.keys()-checked),
                flagged_observations=len(events), uncovered_observations=len(audit["coverage_gaps"]),
                **_summary(matches, audit["review_areas"]), matches=matches)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True, help="map directory containing prepass.json")
    parser.add_argument("--source", type=Path, required=True, help="map directory containing manifest.json")
    parser.add_argument("--review", type=Path, required=True, help="one map's review.json")
    parser.add_argument("--audit", type=Path, required=True, help="JSON report from mapaudit")
    options = parser.parse_args()
    try:
        review = json.loads(options.review.read_bytes())
        audit = json.loads(options.audit.read_bytes())
        source = Snapshot(options.checkpoint, options.source)
        report = correlate(source, review, audit)
        print(json.dumps(report, allow_nan=False, indent=2))
    except (OSError, KeyError, OverflowError, TypeError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()

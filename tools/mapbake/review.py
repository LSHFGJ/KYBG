"""Build a self-contained review index and linked detail comparisons."""
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import math
import multiprocessing
import re
from pathlib import Path

from bake import write_json
from compare import Site, write_comparison
from highpoints import SurfaceScan
from projections import inspect_surfaces
from roof_sheets import inspect_sheets
from storey_scan import inspect_plates
from survey import ABOVE, inspect_tiles

PAGE_SIZE = 8
ANCHOR = "__COVERAGE__"
REASONS = {
    "board": "Restored a thin deck placement with no matching surface at the sampled points.",
    "floor": "Recovered the placed warehouse floor under the existing shell.",
    "overview_roof": "Reused the pitched detail mesh in the distant view.",
    "shared_slab": "Clipped the neighbouring warehouse floor out of this hall.",
    "shed": "Filled a missing cap using the projected roof outline.",
    "shed_frame": "Rebuilt the roof from its sheet placements and the eight verified post positions.",
    "shack": "Preserved the recessed corners of the surveyed roof outline.",
    "shelf_floor": "Removed full floor plates at shelf heights unsupported by the main structure.",
    "panel_roof": "Fitted the cap to placed roof panels and trimmed the upper walls.",
    "greenhouse": "Replaced a flat greenhouse cap with a curved approximation.",
    "gable": "Reconstructed the slope from projected roof facets. Eave height is approximate.",
    "warehouse": "Separated the hall shell, openings and roof from the equipment and floor cuts.",
    "dam": "Rebuilt dam sections separately from adjacent facilities.",
    "port": "Separated individual quay sections and surrounding buildings.",
    "harbour": "Separated the dock, vessel, cranes and nearby structures.",
    "seawall": "Separated the seawall, sheds and crane.",
    "boat": "Separated the hull and cabin from building floors.",
    "pier": "Restored pier boards and piles.",
    "bridge_piers": "Retained the upper supports in both views. Passage clearance over the lower road is approximate.",
    "walkway": "Reconstructed walkways and connections as separate elements.",
    "canopy": "Restored a charging-station canopy and two supports at the surveyed placement.",
    "girder": "Restored an elevated steel support under the overpass.",
    "high_platform": "Recovered an elevated concrete platform from its placed outline.",
    "awning": "Restored the village canopy, crosspieces and posts at the measured height.",
    "porch": "Clipped interior upper floors to the main house, preserving the porch.",
    "trailer": "Restored the trailer floor, roof and side posts. End openings remain clear.",
    "farm_frame": "Recovered the farm shelter roof and posts from the source outline.",
    "garage": "Restored the matched garage frame while keeping the entrance open.",
    "ropeway": "Restored the high platform at a surveyed cable station.",
    "quay": "Rebuilt the continuous dock wall and top from the individual quay sections.",
    "east_quay": "Separated the two quay heights, the shore walls and the open crane frame.",
    "row_roof": "Separated neighbouring roofs while keeping the existing walls and floors.",
    "factory": "Separated the factory roof from the chimney and water tank caps.",
    "industrial_halls": "Separated two adjoining warehouses and restored their individual roofs.",
    "apartment": "Replaced the intersecting slope with a flat cap at the surveyed top height.",
    "village": "Fitted two roof tiers to 60 placed panels, retaining measured gaps.",
    "bungalow": "Fitted the roof to its sheets. The open frame uses surveyed beam positions and approximate supports.",
    "bungalow_wing": "Restored both slopes. Posts use the surveyed layout where available and estimated spacing elsewhere.",
    "thatch": "Fitted both slopes to the measured panels. Supports under the eaves are approximate.",
    "cottage": "Recovered the placed roof panels. Supports under the eaves are approximate.",
    "shipyard_floor": "Opened the central hall through eight inferred levels. Kept the side platforms and upper plate.",
    "shack_sheet": "Restored the nine surveyed roof panels on their support frame.",
    "prison": "Fitted the warehouse ridge to the 66 placed panels and trimmed the upper walls.",
    "woodhouse": "Restored the detached pitched roof and its open post frame.",
    "cargo": "Rebuilt a trailer canopy at its surveyed height, leaving the end opening clear.",
    "farm_shed": "Corrected the shed cap using the separate roof placement.",
    "silos": "Separated the silo caps and kept the projected central openings.",
    "glass_panels": "Recovered missing glasshouse facets outside existing roof coverage.",
    "rural_house": "Reconstructed the pitched roof and trimmed the high walls to meet it.",
    "hangar": "Restored a missing roof panel from its placed outline.",
    "tent": "Restored a pitched canopy and ground supports, keeping the sides open.",
    "town_roof": "Restored the missing main roof from the placed structure and surface height.",
    "storehouse": "Filled uncovered portions of the placed roof sheets at the measured height.",
    "mill_floor": "Removed floor plates introduced by steel coils and handling equipment.",
    "desert_floor": "Removed unsupported floor plates introduced by interior and roof cuts.",
    "snow_hall": "Fitted a missing warehouse cap to its surveyed roof sheets.",
    "storage_roof": "Completed the pitched storage roof, keeping both source openings.",
    "ruin_roof": "Trimmed an oversized cap to the high structures and retained supported areas.",
    "adjacent_floor": "Trimmed the neighbour’s upper floor to its own footprint.",
    "warehouse_floor": "Removed a full warehouse floor introduced by a steel stack.",
    "tenement_floor": "Removed a full floor at the height of a steel pile. Kept the original access geometry.",
    "ship_part": "Clipped the false upper floors to the hull section that introduced them.",
    "courtyard_floor": "Removed a full floor at the chimney base, keeping the two main levels.",
    "alpine_floor": "Removed a chimney-induced upper floor above the main house.",
    "attic_floor": "Removed the unsupported full plate at the attic chimney.",
    "winter_floor": "Removed a chimney-induced floor above the stair landing.",
}
BRIDGE = "Reconstructed a crossing component using its placement and the approach elevations."
CRANE = "Replaced stacked building floors with a simplified crane frame."


def _site(slug, key, report):
    x, z = (round(q) for q in report["center_m"])
    west, bottom, north, east, top, south = report["bounds_m"]
    kind = report["kind"]
    dx, dz = east-west, south-north
    # Frame the visible span, excluding tall underwater supports.
    if report["after"]["deck_area_m2"] > 0:
        bottom = max(bottom, top - max(8, max(dx, dz)*.12))
    y = round((bottom + top) * .5)
    width = math.ceil(max(18, math.hypot(dx, dz)*1.44, (top-bottom)*2.1))
    radius = math.ceil(width*.68)
    angle = -28 if dx >= dz else 62
    title = f"{slug.title()} · {kind.replace('_', ' ').title()} · {x}, {z}"
    return Site(title, (x, y, z), width, angle, 26, (radius, radius),
                owner=key, overview=kind == "overview_roof")


def _page(item, *, source, folder, manifest):
    relative, sites = item
    output = folder / relative
    output.parent.mkdir()
    write_comparison(source, folder / "models", output, sites=sites,
                     sea_level=manifest.get("sea_level_m"), origin=int(manifest["extent_m"][0]))


def _rows(slug, changes):
    pages, rows = {}, []
    for key, reports in sorted(changes.items()):
        for i, note in enumerate(reports):
            name = f"{key}_{i//PAGE_SIZE}/compare.html"
            pages.setdefault(name, []).append(_site(slug, key, note))
            kind = note["kind"]
            default = BRIDGE if kind.endswith("_span") or kind == "road" else CRANE
            before, after = note["before"], note["after"]
            reason = REASONS.get(kind, default)
            if before["slabs"] != after["slabs"]:
                reason += f" Slab levels changed from {before['slabs']} to {after['slabs']}."
            rows.append(dict(tile=key, uid=note["uid"], status="revised", kind=kind.replace("_", " "),
                             x=note["center_m"][0], z=note["center_m"][1],
                             model=", ".join(note["models"]), reason=reason,
                             comparison=f"{slug}/{name}#{i%PAGE_SIZE}"))
    return rows, pages


def _unresolved(manifest, proposals, revised):
    for note in proposals:
        key = note["tile"]
        if (key, note["uid"]) in revised:
            continue
        x, z, x2, z2 = note["pivots_m"]
        checks = note["checks"] or ["template not applied"]
        status = "review"
        reason = "Check component grouping. " + ", ".join(c.replace("_", " ") for c in checks)
        if manifest["slug"] == "paramo" and note["models"] == ["SM_Ruins_Bridge_line"]:
            status = "context"
            reason = "This narrow edge piece cannot establish whether a bridge board is missing."
        yield dict(tile=key, uid=note["uid"], status=status, kind="family",
                   x=round((x+x2)/2, 1), z=round((z+z2)/2, 1),
                   model=", ".join(note["models"]), reason=reason)
    for item in manifest["source_stats"].get("missing_model_refs", []):
        x, z, _ = item["world_m"]
        yield dict(tile=item["location"].split("/")[0], uid=item["location"], status="review",
                   kind="missing source", x=x, z=z, model=item["model_id"],
                   reason="Missing model reference in the original source inventory.")


# The source's "building" label includes equipment and individual floor modules.
# Keep their probe readings available without treating them as whole buildings.
COMPONENT = re.compile(
    r"(?:^|_)(?:(?:gantry)?crane(?:big)?|ramp|ditch|levee|stair(?:case|s)?|balcony|"
    r"billboard|trailer|breakwater|paperlamp|farmirrigator|swampbus|cablecar_support)"
    r"[0-9]*(?:_|$)", re.I)
STOREY = re.compile(r"(.+)_([0-9]+)F(_.*)?$", re.I)


def _lower_storeys(job, models):
    rows = dict(job.get("instances", []))
    for group in job.get("families", []):
        levels = []
        for uid in group:
            row = rows[uid]
            model = models[row[0]]
            match = STOREY.fullmatch(model["name"])
            if match:
                levels.append((uid, match[1], int(match[2]), row, row[7] + model["bbox"][5]))
        for uid, name, floor, row, top in levels:
            if any(other == name and level > floor and peak > top + 2
                   and math.dist(row[5:7], upper[5:7]) < .1
                   and math.dist(row[1:5], upper[1:5]) < .05
                   for _, other, level, upper, peak in levels):
                yield uid


def _context_note(snapshot, lower, lead):
    tile, name = lead["tile"], lead["model"]
    if COMPONENT.search(name):
        return "The component projection alone cannot establish a building roof height."
    if not STOREY.fullmatch(name) or not lead["reason"].startswith(ABOVE):
        return None
    if tile not in lower:
        lower[tile] = set(_lower_storeys(snapshot.jobs[tile], snapshot.models))
    if lead["uid"] in lower[tile]:
        return "An aligned upper storey shares this footprint."
    return None


def roof_findings(snapshot, leads):
    lower = {}
    for lead in leads:
        note = _context_note(snapshot, lower, lead)
        if note:
            yield dict(lead, kind="component sample", status="context", reason=note+" "+lead["reason"])
        else:
            yield lead


def _surface_note(lead):
    if lead["kind"].startswith("surface ") and COMPONENT.search(lead.get("model", "")):
        return dict(lead, status="context")
    return dict(lead)


def surface_rows(rows, leads):
    """Keep a measured conflict visible even when the same group was edited."""
    by_id = {(r["tile"], r["uid"]): _surface_note(r) for r in leads}
    remaining = []
    for row in rows:
        key = row["tile"], row["uid"]
        if key in by_id and row["status"] == "review" and row["kind"] == "roof sample":
            by_id[key]["reason"] += " " + row["reason"]
            continue
        if row["status"] == "revised":
            if key in by_id:
                by_id[key]["comparison"] = row["comparison"]
            yield row
        else:
            remaining.append(row)
    yield from by_id.values()
    yield from remaining


def _survey(snapshot, folder):
    scan = SurfaceScan(snapshot.field.field)
    count, leads = inspect_tiles(snapshot, folder / "models", scan=scan)
    data = dict(checked=count, leads=leads, surfaces=inspect_surfaces(snapshot, scan),
                floors=inspect_plates(snapshot, scan), sheets=inspect_sheets(snapshot, scan))
    write_json(folder / "samples.json", data)
    return data


def review_map(snapshot, folder, changes, *, workers, survey=None):
    manifest = snapshot.manifest
    rows, pages = _rows(snapshot.slug, changes)
    revised = {(r["tile"], r["uid"]) for r in rows}
    proposals = json.loads((folder / "inspection.json").read_bytes())
    rows.extend(_unresolved(manifest, proposals, revised))
    if survey is None:
        survey = _survey(snapshot, folder)
    rows.extend(roof_findings(snapshot, survey["leads"]))
    surfaces = survey.get("surfaces", {})
    rows = list(surface_rows(rows, surfaces.get("leads", [])))
    floors = survey.get("floors", {})
    sheets = survey.get("sheets", {})
    links = {(r["tile"], r["uid"]): r["comparison"] for r in rows if r["status"] == "revised"}
    for lead in floors.get("leads", []) + sheets.get("leads", []):
        link = links.get((lead["tile"], lead["uid"]))
        rows.append(dict(lead, comparison=link) if link else lead)
    job = partial(_page, source=snapshot.source, folder=folder,
                  manifest={k: manifest.get(k) for k in ("sea_level_m", "extent_m")})
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork")) as pool:
        list(pool.map(job, pages.items()))
    data = dict(slug=snapshot.slug, tiles=len(snapshot.tiles), changed_tiles=len(changes),
                instances=sum(len(v.get("instances", [])) for v in snapshot.jobs.values()),
                families=sum(len(v.get("families", [])) for v in snapshot.jobs.values()),
                checked=survey["checked"], aerial_checked=surfaces.get("checked"),
                floor_checked=floors.get("checked"), sheet_checked=sheets.get("checked"),
                sheet_cells=sheets.get("cells"),
                surface_cells=surfaces.get("cells"), extent=manifest["extent_m"], findings=rows)
    write_json(folder / "review.json", data)
    return data


def render_index(output, maps):
    template = Path(__file__).with_name("coverage.html").read_text(encoding="utf-8")
    if template.count(ANCHOR) != 1:
        raise ValueError("missing or ambiguous coverage anchor")
    payload = json.dumps(maps, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    with (output / "coverage.html").open("x", encoding="utf-8") as handle:
        handle.write(template.replace(ANCHOR, payload))

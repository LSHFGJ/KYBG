"""Build a self-contained review index and linked detail comparisons."""
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import math
import multiprocessing
import re
from pathlib import Path

import bank_contact
from bake import write_json
from candidate_views import link_views
from compare import Site, write_comparison
from highpoints import SurfaceScan
from landmarks import annotate
from output_budget import write_text
from projections import inspect_surfaces
from reasons import BRIDGE, CRANE, REASONS
from road_steps import inspect_steps
from roof_sheets import inspect_sheets
from storey_scan import inspect_plates
from support_notes import inspect_supports
from survey import ABOVE, inspect_tiles
from wharf_steps import lost_contacts

PAGE_SIZE = 8
ANCHOR = "__COVERAGE__"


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
    section = kind.endswith("_floor") or kind in {"commercial_attic", "shared_slab", "floor", "lower_road",
                                                    "coil_plate", "ship_platform"}
    return Site(title, (x, y, z), width, angle, 26, (radius, radius),
                owner=key, overview=kind == "overview_roof", section=section)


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
        if note.get("proposal") == "coastal_roof" and not note["checks"]:
            status = "context"
            reason = "Coastal house retained. Its layout alone cannot establish an unsupported extension."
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


def _storeys(group, rows, models):
    for uid in group:
        row = rows[uid]
        model = models[row[0]]
        match = STOREY.fullmatch(model["name"])
        if match:
            yield uid, match[1], int(match[2]), row, row[7] + model["bbox"][5]


def _lower_storeys(job, models):
    rows = dict(job.get("instances", []))
    for group in job.get("families", []):
        levels = list(_storeys(group, rows, models))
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
                roads=inspect_steps(snapshot, folder / "models"),
                supports=inspect_supports(snapshot, folder / "models"),
                floors=inspect_plates(snapshot, scan), sheets=inspect_sheets(snapshot, scan))
    write_json(folder / "samples.json", data)
    return data


def _write_pages(snapshot, folder, pages, *, workers):
    settings = {k: snapshot.manifest.get(k) for k in ("sea_level_m", "extent_m")}
    job = partial(_page, source=snapshot.source, folder=folder, manifest=settings)
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork")) as pool:
        list(pool.map(job, pages.items()))


def _linked_leads(leads, links):
    for lead in leads:
        link = links.get((lead["tile"], lead["uid"]))
        yield dict(lead, comparison=link) if link else lead


def review_map(snapshot, folder, changes, *, workers, survey=None, places=()):
    manifest = snapshot.manifest
    rows, pages = _rows(snapshot.slug, changes)
    revised = {(r["tile"], r["uid"]) for r in rows}
    proposals = json.loads((folder / "inspection.json").read_bytes())
    rows.extend(_unresolved(manifest, proposals, revised))
    if survey is None:
        survey = _survey(snapshot, folder)
    rows.extend(roof_findings(snapshot, survey["leads"]))
    surfaces = survey.get("surfaces", {})
    leads = bank_contact.annotate(snapshot, folder / "models", surfaces.get("leads", []))
    rows = list(surface_rows(rows, leads))
    floors = survey.get("floors", {})
    sheets = survey.get("sheets", {})
    roads = survey.get("roads", {})
    rows.extend(roads.get("leads", []))
    links = {(r["tile"], r["uid"]): r["comparison"] for r in rows if r["status"] == "revised"}
    rows.extend(lost_contacts(snapshot, folder, changes, links=links))
    rows.extend(r for r in survey.get("supports", []) if (r["tile"], r["uid"]) not in revised)
    rows.extend(_linked_leads(floors.get("leads", []) + sheets.get("leads", []), links))
    pages.update(link_views(snapshot, rows, page_size=PAGE_SIZE))
    annotate(rows, places)
    _write_pages(snapshot, folder, pages, workers=workers)
    data = dict(slug=snapshot.slug, tiles=len(snapshot.tiles), changed_tiles=len(changes),
                instances=sum(len(v.get("instances", [])) for v in snapshot.jobs.values()),
                families=sum(len(v.get("families", [])) for v in snapshot.jobs.values()),
                checked=survey["checked"], aerial_checked=surfaces.get("checked"),
                road_rings=roads.get("rings"), road_checked=roads.get("checked"),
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
    write_text(output / "coverage.html", template.replace(ANCHOR, payload))

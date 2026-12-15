"""Build a self-contained review index and linked detail comparisons."""
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import math
import multiprocessing
from pathlib import Path

from bake import write_json
from compare import Site, write_comparison
from survey import inspect_tiles

PAGE_SIZE = 8
ANCHOR = "__COVERAGE__"
REASONS = {
    "board": "Restored a thin deck placement with no matching surface at the sampled points.",
    "floor": "Recovered the placed warehouse floor under the existing shell.",
    "overview_roof": "Reused the pitched detail mesh in the distant view.",
    "shared_slab": "Clipped the neighbouring warehouse floor out of this hall.",
    "shed": "Filled a missing cap using the projected roof outline.",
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
    "walkway": "Reconstructed walkways and connections as separate elements.",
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
        yield dict(tile=key, uid=note["uid"], status="review", kind="family",
                   x=round((x+x2)/2, 1), z=round((z+z2)/2, 1), model=", ".join(note["models"]),
                   reason="Check component grouping. " + ", ".join(c.replace("_", " ") for c in checks))
    for item in manifest["source_stats"].get("missing_model_refs", []):
        x, z, _ = item["world_m"]
        yield dict(tile=item["location"].split("/")[0], uid=item["location"], status="review",
                   kind="missing source", x=x, z=z, model=item["model_id"],
                   reason="Missing model reference in the original source inventory.")


def review_map(snapshot, folder, changes, *, workers, survey=None):
    manifest = snapshot.manifest
    rows, pages = _rows(snapshot.slug, changes)
    revised = {(r["tile"], r["uid"]) for r in rows}
    proposals = json.loads((folder / "inspection.json").read_bytes())
    rows.extend(_unresolved(manifest, proposals, revised))
    if survey is None:
        count, leads = inspect_tiles(snapshot, folder / "models")
        survey = dict(checked=count, leads=leads)
        write_json(folder / "samples.json", survey)
    rows.extend(survey["leads"])
    job = partial(_page, source=snapshot.source, folder=folder,
                  manifest={k: manifest.get(k) for k in ("sea_level_m", "extent_m")})
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork")) as pool:
        list(pool.map(job, pages.items()))
    data = dict(slug=snapshot.slug, tiles=len(snapshot.tiles), changed_tiles=len(changes),
                instances=sum(len(v.get("instances", [])) for v in snapshot.jobs.values()),
                families=sum(len(v.get("families", [])) for v in snapshot.jobs.values()),
                checked=survey["checked"], extent=manifest["extent_m"], findings=rows)
    write_json(folder / "review.json", data)
    return data


def render_index(output, maps):
    template = Path(__file__).with_name("coverage.html").read_text(encoding="utf-8")
    if template.count(ANCHOR) != 1:
        raise ValueError("missing or ambiguous coverage anchor")
    payload = json.dumps(maps, separators=(",", ":"), allow_nan=False).replace("<", r"\u003c")
    with (output / "coverage.html").open("x", encoding="utf-8") as handle:
        handle.write(template.replace(ANCHOR, payload))

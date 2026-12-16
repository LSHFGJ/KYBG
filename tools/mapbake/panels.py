"""Restore surveyed placements discarded before family construction."""
from collections import defaultdict
from dataclasses import dataclass
from math import dist

import numpy as np
from engine.normalize import instance_record
from shapely import polygons, union_all
from shapely.geometry import Polygon

import cargo_shelters
import delta_spans
import elevated_plates
import farm_frames
import garage_frames
import large_eaves
import medium_wings
import ropeway
import shack_panels
import shed_sheets
import station_canopies
import stay_towers
import storehouse_caps
import strip_awnings
import trailer_shells
import tropical_sheets
import viaduct
import woodhouse_roofs
from batch import _replace
from bake import OVERVIEW
from forms import Mesh, prism
from output_budget import write_bytes
from mesh_io import read_mesh
from neighbours import Neighbours
from rebuild import EMPTY, _report
from survey import SURFACE_BAND, absent, samples

FLOOR = "SM_Chimera_Local_Warehouse_01_Floor"
PLANKS = "HM_DES_Dock_Walkway_Boards_01"
TEMPLATES = {
    FLOOR: {"paramo"},
    PLANKS: {"sanhok"},
    "SM_ruins_Bridge01": {"erangel", "paramo"},
    "SM_ruins_Bridge02": {"paramo"},
    "SM_Baltic_HS_Dock_A": {"erangel", "vikendi"},
    "SM_NE_HS_Dock_A": {"rondo"},
    "SM_Tiger_Prison_Residential_01_Bridge": {"taego"},
}
FLOOR_DEPTH = .22
MAX_DEPTH = .4
DOCK_PRECISION_M = .002
PIVOT_DISTANCE = .15

# Only exact names on the surveyed map may use the standalone path.
RESTORERS = {
    (slug, name): (kind, module.restore)
    for slug, kind, module in (
        ("deston", "delta_span", delta_spans),
        ("deston", "trailer", trailer_shells),
        ("rondo", "farm_frame", farm_frames),
        ("haven", "girder", viaduct),
        ("haven", "high_platform", elevated_plates),
        ("vikendi", "ropeway", ropeway),
    )
    for name in module.EXTRA_NAMES
}
RESTORERS["deston", station_canopies.NAME] = ("canopy", station_canopies.build)
RESTORERS["miramar", strip_awnings.NAME] = ("awning", strip_awnings.restore)
for slug in cargo_shelters.MAPS:
    RESTORERS[slug, "Heaven_Trailer_01"] = ("cargo", cargo_shelters.restore)

ASSEMBLIES = {
    "deston": [("shed_frame", shed_sheets)],
    "taego": [("storehouse", storehouse_caps)],
    "sanhok": [("shack_sheet", shack_panels), ("medium_panels", medium_wings),
               ("town_sheet", large_eaves), ("dock_sheet", tropical_sheets)],
    "rondo": [("woodhouse", woodhouse_roofs), ("stay_tower", stay_towers)],
}


@dataclass
class Candidate:
    parts: list
    rule: tuple | None = None
    points: np.ndarray | None = None
    multiple: bool = False


def _assemblies(snapshot):
    grouped = defaultdict(list)
    for kind, module in ASSEMBLIES.get(snapshot.slug, ()):
        for owner, parts in module.collect(snapshot):
            grouped[owner].append(Candidate(parts, (kind, module.restore), multiple=True))
    return grouped


def _garages(parts):
    parts = [p for p in parts if np.isfinite(p["transform"]).all()]
    while parts:
        pivot = parts[0]["transform"][4:]
        group = [p for p in parts if dist(p["transform"][4:], pivot) < PIVOT_DISTANCE]
        keys = {p["key"] for p in group}
        parts = [p for p in parts if p["key"] not in keys]
        if garage_frames.matches_pair(group):
            yield Candidate(group, ("garage", garage_frames.restore), multiple=True)


def _panels(snapshot, raw):
    grouped = {u for family in raw.get("families", []) for u in family}
    garage = []
    for uid, row in raw.get("instances", []):
        if uid in grouped:
            continue
        model = snapshot.models[row[0]]
        if snapshot.slug == "rondo" and model["name"] in garage_frames.EXTRA_NAMES:
            garage.append(instance_record(row, model, key=uid))
            continue
        rule = RESTORERS.get((snapshot.slug, model["name"]))
        if rule or snapshot.slug in TEMPLATES.get(model["name"], ()):
            yield Candidate([instance_record(row, model, key=uid)], rule, samples(model, row))
    yield from _garages(garage)


def _panel(part):
    x, z, bottom, east, south, top = part["local_bounds_m"]
    a, b, c, d, _, _ = part["transform"]
    # The outline is already in world coordinates, including reflected boards.
    if not .2 < abs(a*d-b*c) < 3 or not 0 <= top-bottom <= MAX_DEPTH:
        return None
    mesh = Mesh(part)
    if part["name"] == FLOOR:
        mesh.box((x, top-FLOOR_DEPTH, z), (east, top, south), role="slab")
        return "floor", "slab_0", mesh.faces("slab_0")
    if part["name"] == PLANKS:
        for ring in part["outlines"]:
            mesh.footprint({"outlines": [ring]}, top-bottom, top=top, role="deck")
    else:
        # Use only the footprint of this placement. Never fill gaps between spans.
        mesh.footprint(part, top-bottom, top=top, role="deck")
    return "board", "deck_0", mesh.faces("deck_0")


def _covered(board, layers, top):
    low, high = np.array(board.bounds).reshape(2, 2)
    pieces = []
    for name, faces in layers.items():
        if not name.startswith(("deck_", "slab_", "roof_", "wall_", "stair_")):
            continue
        height = faces[:, :, 1]
        flat = np.max(np.abs(height - top), axis=1) < SURFACE_BAND
        # A supporting pier just below the deck is not a competing surface.
        if name.startswith("wall_"):
            flat &= height.max(1) >= top - DOCK_PRECISION_M
        near = faces[flat & (np.ptp(height, axis=1) < SURFACE_BAND)]
        points = near[:, :, ::2]
        inside = np.all((points.max(1) >= low) & (points.min(1) <= high), axis=1)
        if not np.any(inside):
            continue
        pieces.extend(g for g in polygons(points[inside]) if g.area > 0)
    return union_all(pieces)


def _dock(part, layers):
    a, b, c, d, _, _ = part["transform"]
    bottom, top = part["vertical_bounds_m"]
    if not .2 < abs(a*d-b*c) < 3 or not 0 < top-bottom <= MAX_DEPTH:
        return None
    board = max((Polygon(r) for r in part["outlines"]), key=lambda p: p.area)
    # Adjacent boards often overlap at one end. Clip only their shared area.
    missing = board.difference(_covered(board, layers, top), grid_size=DOCK_PRECISION_M)
    faces = prism(missing, bottom=bottom, top=top)
    return {"deck_0": faces} if len(faces) else None


def _addition(candidate, mesh, field):
    part = candidate.parts[0]
    if candidate.rule:
        kind, restore = candidate.rule
        return kind, restore(candidate.parts if candidate.multiple else part, mesh, field)
    if part["name"].endswith("_Dock_A"):
        return "board", _dock(part, mesh)
    if absent(mesh, candidate.points, part["vertical_bounds_m"][1]):
        panel = _panel(part)
        if panel:
            kind, name, faces = panel
            return kind, {name: faces}
    return None, None


def _restore(candidates, blob, *, field, nearby=None):
    mesh = read_mesh(blob)
    context = mesh.copy()
    for name, faces in (nearby or {}).items():
        context[name] = np.concatenate([mesh.get(name, EMPTY), faces])
    updated, reports, additions = {}, [], []
    for candidate in candidates:
        kind, fresh = _addition(candidate, context, field)
        if not fresh:
            continue
        note = _report(kind, candidate.parts, {}, fresh=fresh)
        note["uid"] = candidate.parts[0]["key"]
        reports.append(note)
        for name, faces in fresh.items():
            # Subsequent placements must check both baked and newly added faces.
            mesh[name] = np.concatenate([mesh.get(name, EMPTY), faces])
            context[name] = np.concatenate([context.get(name, EMPTY), faces])
            updated[name] = mesh[name]
            additions.append(faces)
    return updated, reports, additions


def complete(snapshot, revised, changes):
    path = revised / OVERVIEW
    original = path.read_bytes() if path.exists() else snapshot.overview
    overview = read_mesh(original)
    updates = {}
    cells = None
    groups = _assemblies(snapshot)
    for key, raw in sorted(snapshot.jobs.items()):
        candidates = [*_panels(snapshot, raw), *groups[key]]
        if not candidates:
            continue
        if cells is None:
            cells = Neighbours(snapshot, revised)
        nearby = cells.around(key, [p for c in candidates for p in c.parts])
        blob = cells.blob(key)
        layers, notes, faces = _restore(candidates, blob, field=snapshot.field, nearby=nearby)
        if not layers:
            continue
        write_bytes(cells.tiles / (key + ".glb"), _replace(blob, layers))
        cells.include(key, faces)
        changes.setdefault(key, []).extend(notes)
        label = "City_" + key
        updates[label] = np.concatenate([overview.get(label, EMPTY), *faces])
    if updates:
        write_bytes(path, _replace(original, updates))

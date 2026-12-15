"""Restore explicit, thin placements discarded before family construction."""
from collections import defaultdict
import numpy as np
from engine.normalize import instance_record

from batch import _replace
from bake import OVERVIEW
from forms import Mesh
from mesh_io import read_mesh
from rebuild import EMPTY, _report
from survey import absent, samples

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


def _panels(snapshot, raw):
    grouped = {u for family in raw.get("families", []) for u in family}
    for uid, row in raw.get("instances", []):
        model = snapshot.models[row[0]]
        if uid not in grouped and snapshot.slug in TEMPLATES.get(model["name"], ()):
            yield instance_record(row, model, key=uid), samples(model, row)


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


def _restore(candidates, blob):
    mesh = read_mesh(blob)
    additions, reports = defaultdict(list), []
    for part, points in candidates:
        if not absent(mesh, points, part["vertical_bounds_m"][1]):
            continue
        panel = _panel(part)
        if not panel:
            continue
        kind, name, faces = panel
        additions[name].append(faces)
        reports.append(_report(kind, [part], {}, fresh={name: faces}))
        mesh[name] = np.concatenate([mesh.get(name, EMPTY), faces])
    return {k: mesh[k] for k in additions}, reports, [f for group in additions.values() for f in group]


def complete(snapshot, revised, changes):
    path = revised / OVERVIEW
    original = path.read_bytes() if path.exists() else snapshot.overview
    overview = read_mesh(original)
    updates = {}
    for key, raw in sorted(snapshot.jobs.items()):
        candidates = list(_panels(snapshot, raw))
        if not candidates:
            continue
        detail = revised / "tiles" / (key + ".glb")
        blob = detail.read_bytes() if detail.exists() else snapshot.detail(key)
        layers, notes, faces = _restore(candidates, blob)
        if not layers:
            continue
        detail.write_bytes(_replace(blob, layers))
        changes.setdefault(key, []).extend(notes)
        label = "City_" + key
        updates[label] = np.concatenate([overview.get(label, EMPTY), *faces])
    if updates:
        path.write_bytes(_replace(original, updates))

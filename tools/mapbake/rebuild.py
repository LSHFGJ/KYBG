"""Rebuild only identified structural groups from the matching bake checkpoint."""
from collections import defaultdict

import numpy as np
from tiled_pipeline import architecture, massing
from tiled_pipeline.export import indexed
from tiled_pipeline.resources import bounds, parse_key

from bridges import BROKEN, COMPANIONS, DAMAGED_DECK, STAIRS, WALKWAY, WHARF, bridge, is_span
from buildings import HALLS, rebuild_hall
from cranes import NAMES, crane
from forms import Mesh

BOAT = "SM_DO_FishingBoat_01"
DIKE = "SM_Baltic_Wharf_Dike_"
PAD = "Floor_2500x2500x100"
# Limit inferred industrial shells to the reviewed site. Classification uses
# model names and pivots, including components owned by a neighbouring tile.
PORT = (3495, 3155)
PORT_RADIUS = 180
ROAD_PROPS = {"SM_Baltic_Uaz_452", "SM_Baltic_trench_soil_cover_04", "SM_Baltic_trench_soil_cover_05"}
HALL_PARTS = ("SM_Baltic_Roof_Sheet_", "SM_Baltic_HS_WareHouse_01_metal",
              "Erangel_Large_Warehouse_Floor", "SM_Baltic_Wharf_Generator_")
EMPTY = np.empty((0, 3, 3), dtype="<f4")


def identify(names, *, near_port):
    if (BROKEN in names) != (DAMAGED_DECK in names):
        raise ValueError("missing companion for damaged span")
    if names == {WALKWAY} or (names and names <= STAIRS):
        return "walkway"
    if any(map(is_span, names)) and all(map(is_span, names - COMPANIONS - ROAD_PROPS)):
        return "road"
    return _port(names) if near_port else None


def _port(names):
    if all(n.startswith((WHARF, DIKE)) for n in names) and any(n.startswith(WHARF) for n in names):
        return "pier"
    if names == {BOAT}:
        return "boat"
    other = names - NAMES.keys() - HALLS.keys() - {PAD, BOAT}
    if any(not n.startswith(HALL_PARTS) for n in other):
        return None
    if names & HALLS.keys():
        return "warehouse"
    return "crane" if names & NAMES.keys() else None


def classify(parts):
    near = any(np.linalg.norm(np.subtract(p["transform"][4:], PORT)) < PORT_RADIUS for p in parts)
    return identify({p["name"] for p in parts}, near_port=near)


def _harbour(part, mesh):
    name = part["name"]
    x, z, low, end, side, top = part["local_bounds_m"]
    if name in HALLS:
        rebuild_hall(part, mesh)
    elif name == "Erangel_Large_Warehouse_Floor":
        mesh.footprint(part, top-low-.02, top=top-.02, role="wall")
    elif name in ROAD_PROPS:
        mesh.footprint(part, top-low, top=top, role="yard")
    elif name == PAD or name.startswith(DIKE):
        mesh.box((x, low, z), (end, top, side), role="deck")
    elif name == BOAT:
        # Hull, wheelhouse and mast. Cabin cuts never create floor levels.
        mesh.box((x+1, low, z+.3), (end-1, 2.4, side-.3))
        mesh.box((-5, 2.4, -1.7), (0, 5.8, 1.7))
        mesh.beam((-2, 5.8, 0), (-2, top, 0), .14)
    elif name.startswith("SM_Baltic_Wharf_Generator_"):
        mesh.box((x, low, z), (end, top, side))


def construct(parts):
    layers = defaultdict(list)
    for part in parts:
        mesh = Mesh(part)
        if not (bridge(part, mesh) or crane(part, mesh)):
            _harbour(part, mesh)
        for layer in mesh.layers:
            layers[layer].append(mesh.faces(layer))
    if not layers:
        raise ValueError("no replacement for group")
    return {k: np.concatenate(v) for k, v in layers.items()}


def summarize(layers):
    decks = layers.get("deck_0", EMPTY).astype(float)
    # Top-facing deck area only. Vertical fascia and bottom faces do not count.
    a, b, c = decks.transpose(1, 0, 2)
    area = np.maximum(0, np.cross(b-a, c-a)[:, 1]).sum() / 2
    return dict(deck_area_m2=round(float(area), 1),
                slabs=sorted(int(k.split("_")[1]) for k in layers if k.startswith("slab_")),
                top_m=round(max((float(v[:, :, 1].max()) for v in layers.values() if len(v)), default=0), 2))


def _faces(nodes, context):
    groups, field = context
    batches, _ = architecture.batches({"groups": groups, "nodes": nodes}, field)
    layers = {}
    for (role, level), faces in batches.items():
        mesh = indexed(faces)
        if len(mesh["indices"]):
            layers[f"{role}_{level}"] = mesh["POSITION"][mesh["indices"]].reshape(-1, 3, 3)
    return layers


def _city(raw, groups, field):
    data = dict(decks=raw.get("decks", []))
    for group in groups:
        massing.silhouette(group, data)
    model = massing.horizon(data, field)
    if not model.indices:
        return EMPTY
    return np.asarray(model.positions, dtype="<f4")[model.indices].reshape(-1, 3, 3)


def changes(current, original, revised):
    result = {}
    for key in sorted(original.keys() | revised.keys()):
        old, new = original.get(key, EMPTY), revised.get(key, EMPTY)
        if np.array_equal(old, new):
            continue
        if not np.array_equal(current.get(key, EMPTY), old):
            raise ValueError(f"checkpoint disagrees with source layer {key}")
        result[key] = new
    return result


def _modified(body, context, stairs):
    removed, reports, additions = set(), [], defaultdict(list)
    for group in body["groups"]:
        parts = group["parts"]
        kind = classify(parts)
        if kind is None:
            continue
        fresh = construct(parts)
        old = _faces([n for n in body["nodes"] if n["group"] == group["id"]], context)
        point = group["plan"].centroid
        reports.append(dict(kind=kind, center_m=[round(point.x, 1), round(point.y, 1)],
                            models=sorted({p["name"] for p in parts}),
                            before=summarize(old), after=summarize(fresh)))
        removed.add(group["id"])
        for name, faces in fresh.items():
            additions[name].append(faces)
    if stairs:
        fresh = construct(stairs)
        for name, faces in fresh.items():
            additions[name].append(faces)
        reports.append(dict(kind="walkway", models=sorted({p["name"] for p in stairs}),
                            before=summarize({}), after=summarize(fresh)))
    return removed, reports, additions


def rebuild(key, raw, *, field, models, current, overview):
    data = architecture.realize(raw, models, bounds(parse_key(key), field.origin))
    body = architecture.geometry(data, field)
    groups, nodes = body["groups"], body["nodes"]
    context = groups, field
    stairs = [p for p in data["instances"] if p["name"] in STAIRS]
    removed, reports, additions = _modified(body, context, stairs)
    if not reports:
        raise ValueError(f"no matching group in {key}")
    keep = [g for g in groups if g["id"] not in removed]
    retained = [n for n in nodes if n["group"] not in removed]
    new = _faces(retained, context)
    city = [_city(raw, keep, field)]
    for name, faces in additions.items():
        new[name] = np.concatenate([new.get(name, EMPTY), *faces])
        city.extend(faces)
    label = "City_" + key
    far = changes(overview, {label: _city(raw, groups, field)}, {label: np.concatenate(city)})
    return changes(current, _faces(nodes, context), new), far, reports

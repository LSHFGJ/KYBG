"""Rebuild only identified structural groups from the matching bake checkpoint."""
from collections import defaultdict

import numpy as np
from tiled_pipeline import architecture, massing
from tiled_pipeline.export import indexed
from tiled_pipeline.resources import bounds, parse_key

import house_groups
import pier_passages
from bridges import BROKEN, COMPANIONS, DAMAGED_DECK, STAIRS, WALKWAY, WHARF, bridge, is_span
from buildings import HALLS, rebuild_hall
from cranes import NAMES, crane
from floor_labels import realign
from forms import Mesh
from snow_spans import clear_rocks
from rules import SUPPORT, extras, replacement, special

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


def classify(parts, *, slug="erangel"):
    kind = special(slug, parts)
    if kind or slug != "erangel":
        return kind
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


def _faces(nodes, context, *, decks=()):
    groups, field = context
    batches, _ = architecture.batches({"groups": groups, "nodes": nodes}, field)
    if decks:
        spline = massing.deck_mesh({"decks": decks}, field)
        if spline.indices:
            batches[("deck", 0)].append(np.asarray(spline.positions, dtype="<f4")[spline.indices])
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


def _report(kind, parts, old, *, fresh):
    vertices = np.concatenate(list(fresh.values())).reshape(-1, 3)
    if not np.isfinite(vertices).all():
        raise ValueError(f"non-finite replacement: {kind}")
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    point = (low + high) / 2
    return dict(kind=kind, uid=min(p["key"] for p in parts),
                center_m=[round(float(point[i]), 1) for i in (0, 2)],
                bounds_m=np.round(np.r_[low, high].astype(float), 2).tolist(),
                models=sorted({p["name"] for p in parts}),
                before=summarize(old), after=summarize(fresh))


def _keep_access(group, nodes, layers):
    """The baker attaches nearby stairs and landings to the nearest shell.

    A replacement receives only the shell's parts. Do not discard attached
    placements when it replaces the old walls and inferred floor plates.
    """
    old, fresh = layers
    members = set(group.get("keys", ()))
    attached = set()
    for node in nodes:
        source = node.get("audit", {}).get("source")
        if source and source not in members and node["role"] in ("stair", "balcony"):
            attached.add(node["role"])
    kept = {name: faces for name, faces in old.items()
            if name.split("_", 1)[0] in attached and name not in fresh}
    return {**fresh, **kept} if kept else fresh


def _families(body, context, *, slug, plan):
    groups, field = context
    pending = plan.approved.copy() if plan else {}
    for group in groups:
        parts = group["parts"]
        scheduled = pending.pop(frozenset(p["key"] for p in parts), None)
        kind = scheduled or classify(parts, slug=slug)
        if kind is None:
            continue
        nodes = [n for n in body["nodes"] if n["group"] == group["id"]]
        old = _faces(nodes, ([group], field))
        fresh = replacement(kind, parts, old, field=field, fallback=construct, group=group)
        if plan:
            fresh = plan.support(kind, parts, fresh)
        if scheduled and not fresh:
            raise ValueError(f"could not rebuild scheduled {scheduled} in {group['id']}")
        if fresh:
            retained = _keep_access(group, nodes, (old, fresh))
            yield group, kind, old, realign(kind, old, retained)
    if pending:
        raise ValueError("missing scheduled roof groups")


def _modified(body, context, independent, *, slug, plan=None):
    removed, reports, additions, horizons = set(), [], defaultdict(list), []
    for group, kind, old, fresh in _families(body, context, slug=slug, plan=plan):
        if kind != "overview_roof":
            if not changes(old, old, fresh):
                continue
            removed.add(group["id"])
            for name, faces in fresh.items():
                additions[name].append(faces)
        horizons.append((group["id"], fresh))
        reports.append(_report(kind, group["parts"], old, fresh=fresh))
    if independent:
        kind = SUPPORT.get(slug, "walkway")
        fresh = replacement(kind, independent, {}, field=context[1], fallback=construct)
        for name, faces in fresh.items():
            additions[name].append(faces)
        horizons.append((None, fresh))
        reports.append(_report(kind, independent, {}, fresh=fresh))
    return removed, reports, additions, horizons


def _far(raw, context, horizons, *, label, overview):
    groups, field = context
    hidden = {uid for uid, _ in horizons}
    keep = [g for g in groups if g["id"] not in hidden]
    city = [_city(raw, keep, field)]
    for _, layers in horizons:
        city.extend(layers.values())
    return changes(overview, {label: _city(raw, groups, field)}, {label: np.concatenate(city)})


def _apply_houses(body, context, edits, *, plan):
    removed, reports, additions, horizons = edits
    groups, field = context
    indexed = {frozenset(p["key"] for p in g["parts"]): g for g in groups}
    for anchor, house in plan.houses.items():
        group = indexed[frozenset([anchor])]
        nodes = [n for n in body["nodes"] if n["group"] == group["id"]]
        old = _faces(nodes, ([group], field))
        fresh = house_groups.replace(house, old)
        for name, faces in fresh.items():
            additions[name].append(faces)
        removed.add(group["id"])
        horizons.append((group["id"], fresh))
        reports.append(dict(_report("village", house[0], old, fresh=fresh), uid=anchor))
    for members, base in plan.retired.items():
        group = indexed[members]
        if group["id"] in removed:
            raise ValueError("overlapping house repairs")
        removed.add(group["id"])
        nodes = [n for n in body["nodes"] if n["group"] == group["id"]]
        old = _faces(nodes, ([group], field))
        walls = house_groups.lower_walls(base, old)
        for name, faces in walls.items():
            additions[name].append(faces)
        horizons.append((group["id"], walls))


def _apply_piers(instances, nodes, edits, *, piers, context):
    if not piers:
        return nodes
    _, reports, additions, horizons = edits
    retained, selected = pier_passages.split(nodes, piers)
    parts = {p["key"]: p for p in instances if p["key"] in piers}
    walls = []
    for node in selected:
        part = parts[node["audit"]["source"]]
        if pier_passages.crosses(part):
            walls.append(pier_passages.opening(part))
        else:
            walls.append(_faces([node], context)["wall_0"])
    fresh = {"wall_0": np.concatenate(walls)}
    additions["wall_0"].append(fresh["wall_0"])
    horizons.append((None, fresh))
    reports.append(_report("bridge_piers", list(parts.values()), _faces(selected, context), fresh=fresh))
    return retained


def rebuild(key, raw, *, field, models, current, overview, slug="erangel", plan=None, piers=()):
    data = architecture.realize(raw, models, bounds(parse_key(key), field.origin))
    body = architecture.geometry(data, field)
    groups, nodes = body["groups"], body["nodes"]
    context = groups, field
    independent = extras(slug, data["instances"], raw.get("families", []))
    edits = _modified(body, context, independent, slug=slug, plan=plan)
    removed, reports, additions, horizons = edits
    if plan:
        _apply_houses(body, context, edits, plan=plan)
    retained = _apply_piers(data["instances"], nodes, edits, piers=piers, context=context)
    if not horizons:
        return {}, {}, []
    far = _far(raw, context, horizons, label="City_" + key, overview=overview)
    if not removed and not additions:
        return {}, far, reports
    retained = [n for n in retained if n["group"] not in removed]
    decks = raw.get("decks", [])
    new = _faces(retained, context, decks=decks)
    for name, faces in additions.items():
        new[name] = np.concatenate([new.get(name, EMPTY), *faces])
    if slug == "vikendi" and "rock_0" in new:
        for (_, layers), note in zip(horizons, reports, strict=True):
            if note["kind"] == "snow_span":
                new["rock_0"] = clear_rocks(new["rock_0"], layers["deck_0"])
    return changes(current, _faces(nodes, context, decks=decks), new), far, reports

"""Regenerate changed cells in a fresh directory. Requires a POSIX fork context."""
from collections import Counter, defaultdict
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
from pathlib import Path
from types import SimpleNamespace

import numpy as np

import boardwalk_grade
import east_boardwalk
import house_groups
import landings
import pier_passages
import road_grades
import stacked_roads
import urban_spans
import west_boardwalk
from bake import OVERVIEW, write_json
from mesh_io import read_mesh, replace_mesh
from output_budget import write_bytes
from rebuild import rebuild
from revisions import EMPTY, report


# Each worker inherits the same read-only input, including the height grids.
def _init(inputs, overview, output):
    global _snapshot, _plans, _piers, _crossing, _grades, _overview, _output
    _snapshot, _plans, _piers, _crossing, _grades = inputs
    _overview, _output = overview, output


def _replace(blob, layers):
    original = read_mesh(blob)
    result = replace_mesh(blob, layers)
    expected = {k: v for k, v in (original | layers).items() if len(v)}
    actual = read_mesh(result)
    if actual.keys() != expected.keys() or any(
            not np.array_equal(actual[k], v) for k, v in expected.items()):
        raise ValueError("GLB round trip changed the geometry")
    return result


def _tile(key):
    s = _snapshot
    try:
        blob = s.detail(key)
        current = read_mesh(blob)
        near, far, notes = rebuild(key, s.jobs[key], field=s.field, models=s.models,
                                   current=current, overview=_overview, slug=s.slug,
                                   plan=_plans.get(key), piers=_piers.get(key, ()),
                                   crossing=_crossing, grades=_grades.get(key))
        landings.connect(s, key, notes, detail=current, decks=near.get("deck_0"),
                         overview=_overview, updates=far)
        if near:
            write_bytes(_output / (key + ".glb"), _replace(blob, near))
        return key, far, notes, bool(near)
    except Exception as exc:
        raise ValueError(f"{s.slug}/{key}: {exc}") from exc


def _boardwalks(snapshot, tiles, changes, *, overview, updates):
    # On the west bank the adjoining deck is itself a repair. On the east
    # bank an old sloping wall masks a missing panel until the bridge is built.
    if snapshot.slug != "vikendi":
        return

    def detail(key):
        path = tiles / (key + ".glb")
        return path.read_bytes() if path.exists() else snapshot.detail(key)

    current = SimpleNamespace(slug=snapshot.slug, field=snapshot.field,
                              jobs=snapshot.jobs, detail=detail)
    far = overview | updates
    groups = defaultdict(dict)
    for rule in (west_boardwalk, east_boardwalk):
        for key, index, faces in rule.prepare(current, far):
            if index in groups[key]:
                raise ValueError(f"duplicate boardwalk panel {key}/{index}")
            groups[key][index] = faces
    boardwalk_grade.connect(groups, detail, overview=far, updates=updates)
    for key, panels in groups.items():
        blob = detail(key)
        city = "City_" + key
        existing = read_mesh(blob).get("deck_0", EMPTY)
        deck = np.concatenate([existing, *panels.values()])
        write_bytes(tiles / (key + ".glb"), _replace(blob, {"deck_0": deck}))
        updates[city] = np.concatenate([far.get(city, EMPTY), *panels.values()])
        for index, faces in panels.items():
            part = dict(name="Boardwalk", key=f"{key}/deck/{index}")
            note = report("boardwalk", [part], {}, fresh={"deck_0": faces})
            changes.setdefault(key, []).append(note)


def _rebuild_tiles(ordered, args, workers):
    # Derive support plans from the actual work list, including partial bakes.
    inputs, _, _ = args
    snapshot, plans, *_ = inputs
    house_groups.include_frames(snapshot, plans, ordered)
    updates, changes = {}, {}
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork"),
                             initializer=_init, initargs=args) as pool:
        for key, far, reports, changed in pool.map(_tile, ordered):
            # A neighbouring owner may only retire the old roof fragments.
            updates.update(far)
            if reports or changed or far:
                changes[key] = reports
    return updates, changes


def regenerate(snapshot, output: Path, *, workers):
    findings = snapshot.inspect()
    plans = house_groups.schedule(snapshot)
    piers = pier_passages.plan(snapshot)
    overview = read_mesh(snapshot.overview)
    grades = road_grades.prepare(snapshot, overview)
    keys = {f["tile"] for f in findings if f["proposal"]} | plans.keys() | piers.keys()
    keys.update(grades)
    # Start expensive tiles first and merge in a stable order.
    ordered = sorted(keys, key=lambda k: (-snapshot.tiles[k]["mesh_seconds"], k))
    print(snapshot.slug, len(keys), Counter(n["proposal"] for n in findings), flush=True)
    tiles = output / "models" / "tiles"
    tiles.mkdir(parents=True)
    write_json(output / "inspection.json", findings)
    crossing = stacked_roads.prepare(snapshot, piers, overview)
    args = (snapshot, plans, piers, crossing, grades), overview, tiles
    updates, changes = _rebuild_tiles(ordered, args, workers)
    pier_passages.confirm(piers, changes)
    stacked_roads.confirm(crossing, changes)
    _boardwalks(snapshot, tiles, changes, overview=overview, updates=updates)
    urban_spans.confirm(snapshot, changes, overview | updates)
    if updates:
        write_bytes(tiles.parent / OVERVIEW, _replace(snapshot.overview, updates))
    print(snapshot.slug, len(changes), Counter(n["kind"] for rs in changes.values() for n in rs), flush=True)
    return changes

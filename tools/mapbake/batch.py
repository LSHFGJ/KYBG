"""Regenerate changed cells in a fresh directory. Requires a POSIX fork context."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
from pathlib import Path

import numpy as np

import house_groups
import landings
import pier_passages
import road_grades
import stacked_roads
import urban_spans
from bake import OVERVIEW, write_json
from mesh_io import read_mesh, replace_mesh
from rebuild import rebuild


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
            (_output / (key + ".glb")).write_bytes(_replace(blob, near))
        return key, far, notes, bool(near)
    except Exception as exc:
        raise ValueError(f"{s.slug}/{key}: {exc}") from exc


def regenerate(snapshot, output: Path, *, workers):
    findings = snapshot.inspect()
    plans = house_groups.schedule(snapshot)
    piers = pier_passages.plan(snapshot)
    overview = read_mesh(snapshot.overview)
    grades = road_grades.prepare(snapshot, overview)
    keys = {f["tile"] for f in findings if f["proposal"]} | plans.keys() | piers.keys()
    keys.update(grades)
    house_groups.include_frames(snapshot, plans, keys)
    # Start expensive tiles first and merge in a stable order.
    ordered = sorted(keys, key=lambda k: (-snapshot.tiles[k]["mesh_seconds"], k))
    print(snapshot.slug, len(keys), Counter(n["proposal"] for n in findings), flush=True)
    tiles = output / "models" / "tiles"
    tiles.mkdir(parents=True)
    write_json(output / "inspection.json", findings)
    updates, changes = {}, {}
    crossing = stacked_roads.prepare(snapshot, piers, overview)
    args = (snapshot, plans, piers, crossing, grades), overview, tiles
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork"),
                             initializer=_init, initargs=args) as pool:
        for key, far, reports, changed in pool.map(_tile, ordered):
            # A neighbouring owner may only retire the old roof fragments.
            updates.update(far)
            if reports or changed or far:
                changes[key] = reports
    pier_passages.confirm(piers, changes)
    stacked_roads.confirm(crossing, changes)
    urban_spans.confirm(snapshot, changes, overview | updates)
    if updates:
        (tiles.parent / OVERVIEW).write_bytes(_replace(snapshot.overview, updates))
    print(snapshot.slug, len(changes), Counter(n["kind"] for rs in changes.values() for n in rs), flush=True)
    return changes

"""Regenerate changed cells in a fresh directory. Requires a POSIX fork context."""
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
import multiprocessing
from pathlib import Path

import numpy as np

from bake import OVERVIEW, write_json
from mesh_io import read_mesh, replace_mesh
from rebuild import rebuild


# Each worker inherits the same read-only input, including the height grids.
def _init(snapshot, overview, output):
    global _snapshot, _overview, _output
    _snapshot, _overview, _output = snapshot, overview, output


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
        near, far, notes = rebuild(key, s.jobs[key], field=s.field, models=s.models,
                                   current=read_mesh(blob), overview=_overview, slug=s.slug)
        if near:
            (_output / (key + ".glb")).write_bytes(_replace(blob, near))
        return key, far, notes
    except Exception as exc:
        raise ValueError(f"{s.slug}/{key}: {exc}") from exc


def regenerate(snapshot, output: Path, *, workers):
    findings = snapshot.inspect()
    keys = {f["tile"] for f in findings if f["proposal"]}
    # Start expensive tiles first and merge in a stable order.
    ordered = sorted(keys, key=lambda k: (-snapshot.tiles[k]["mesh_seconds"], k))
    print(snapshot.slug, len(keys), Counter(n["proposal"] for n in findings), flush=True)
    tiles = output / "models" / "tiles"
    tiles.mkdir(parents=True)
    write_json(output / "inspection.json", findings)
    overview = read_mesh(snapshot.overview)
    updates, changes = {}, {}
    args = snapshot, overview, tiles
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork"),
                             initializer=_init, initargs=args) as pool:
        for key, far, reports in pool.map(_tile, ordered):
            if reports:
                updates.update(far)
                changes[key] = reports
    if updates:
        (tiles.parent / OVERVIEW).write_bytes(_replace(snapshot.overview, updates))
    print(snapshot.slug, len(changes), Counter(n["kind"] for rs in changes.values() for n in rs), flush=True)
    return changes

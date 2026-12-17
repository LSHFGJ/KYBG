"""Build complete map packs without editing or linking the source files."""
from concurrent.futures import ProcessPoolExecutor
from functools import partial
import json
import multiprocessing

import framing
import numpy as np
import pack_overview

from bake import OVERVIEW, _pack_tile, _row, check_tile_limits, write_json
from batch import _replace
from mesh_io import read_mesh
from output_budget import copyfile, write_bytes

MAPS = tuple(pack_overview.SLUGS)
VARIANTS = ("exact_zstd", "zstd", "exact", "packed")
RESERVED = "m3-fixed/scene.ktile"
MAX_SLIVER_WIDTH = .0005


def index(source):
    data = json.loads((source / "packing.json").read_bytes())
    rows = {meta["name"]: _row(meta) for meta in data["tiles"]}
    if len(rows) != len(data["tiles"]):
        raise ValueError("duplicate manifest row")
    return rows


def verify_sources(snapshot, rows):
    slug = snapshot.slug
    expected = {f"{slug}/{key}.ktile" for key in snapshot.tiles}
    if expected != {name for name in rows if name.startswith(slug + "/")}:
        raise ValueError(f"pack tile set differs for {slug}")
    for key, tile in snapshot.tiles.items():
        row = rows[f"{slug}/{key}.ktile"]
        if row["slug"] != slug or row["source_sha256"] != tile["sha256"]:
            raise ValueError(f"pack and GLB disagree for {slug}/{key}")


def _normal(faces):
    a, b, c = faces.transpose(1, 0, 2)
    return np.cross(b-a, c-a)


def stable_faces(faces, center):
    # Detailed cuts may collapse in the much larger overview frame. Only
    # discard slivers that actually collapse or invert in local float32.
    local = faces.astype(float) - center
    before, after = _normal(local), _normal(local.astype("<f4").astype(float))
    bad = (before != 0).any(axis=1) & ((before * after).sum(axis=1) <= 0)
    if not bad.any():
        return faces
    edges = np.roll(local[bad], 1, axis=1) - local[bad]
    width = np.linalg.norm(before[bad], axis=1) / np.linalg.norm(edges, axis=2).max(axis=1)
    if width.max() > MAX_SLIVER_WIDTH:
        raise ValueError("overview triangle too large to discard")
    return faces[~bad]


def _stabilize(path):
    blob = path.read_bytes()
    mesh = read_mesh(blob)
    points = [v.reshape(-1, 3) for k, v in mesh.items() if k != "Water"]
    low = np.min([v.min(0) for v in points], axis=0).astype(float)
    high = np.max([v.max(0) for v in points], axis=0).astype(float)
    center = (high + low) * [.5, 0, .5]
    updates = {}
    for name, faces in mesh.items():
        if name.startswith("City_"):
            kept = stable_faces(faces, center)
            if len(kept) != len(faces):
                updates[name] = kept
    if updates:
        write_bytes(path, _replace(blob, updates))


def _overview(revised, original, slug):
    if (revised / OVERVIEW).is_file():
        _stabilize(revised / OVERVIEW)
        blob, _ = pack_overview.build_overview(revised.resolve())
    else:
        blob = (original / "exact_zstd" / slug / "overview.ktile").read_bytes()
    raw = framing.unpack(blob)
    check_tile_limits(raw, slug + "/overview.ktile")
    compressed = framing.packet(raw, framing.ZLIB)
    if framing.unpack(compressed) != raw:
        raise ValueError(f"overview compression mismatch for {slug}")
    return blob, compressed


def _copy(original, output, name):
    for variant in VARIANTS:
        copyfile(original / variant / name, output / variant / name)


def write_map(snapshot, rows, revised, *, original, output, workers):
    slug = snapshot.slug
    verify_sources(snapshot, rows)
    zstd, zlib = _overview(revised, original, slug)
    for variant in VARIANTS:
        folder = output / variant / slug
        folder.mkdir(parents=True)
        write_bytes(folder / "overview.ktile", zstd if variant.endswith("zstd") else zlib)
    modified = {tile.stem for tile in (revised / "tiles").glob("*.glb")}
    if not modified <= snapshot.tiles.keys():
        raise ValueError("unlisted revised tile")
    worker = partial(_pack_tile, revised, output, slug=slug, variants=VARIANTS)
    with ProcessPoolExecutor(max_workers=workers, mp_context=multiprocessing.get_context("fork")) as pool:
        for row in pool.map(worker, sorted(modified)):
            name = row["name"]
            if row["origin"] != rows[name]["origin"]:
                raise ValueError(f"changed map origin for {name}")
            rows[name] = row
    for key in sorted(snapshot.tiles.keys() - modified):
        _copy(original, output, f"{slug}/{key}.ktile")
    print(slug, len(modified), "detail tiles repacked", flush=True)


def finish(rows, original, output):
    if RESERVED in rows:
        for variant in VARIANTS:
            (output / variant / "m3-fixed").mkdir()
        _copy(original, output, RESERVED)
    if any(name != RESERVED and name.split("/")[0] not in MAPS for name in rows):
        raise ValueError("unexpected map in source manifest")
    (output / "basemaps").mkdir()
    for name in ["index.json", *(s+".kbm" for s in MAPS)]:
        copyfile(original / "basemaps" / name, output / "basemaps" / name)
    write_json(output / "packing.json", {"tiles": list(rows.values())})

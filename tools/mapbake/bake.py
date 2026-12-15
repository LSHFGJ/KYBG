"""Inspect trusted Whitebox Engine checkpoints. Optionally build an Erangel preview.

Run with the engine root and its native_poc directory on PYTHONPATH. Nothing
is fetched. The checkpoint, source GLBs and existing viewer pack stay read-only.
"""
import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import shutil

import framing
import pack_overview
import pack_tiles

from compare import write_comparison
from mesh_io import read_mesh, replace_mesh
from rebuild import rebuild
from snapshot import Snapshot

SLUG = "erangel"
OVERVIEW = "overview_terrain.glb"
VARIANTS = ("exact_zstd", "zstd")


def write_json(path, data):
    with path.open("x", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=True, indent=2, allow_nan=False)
        f.write("\n")


def revise(snapshot, keys, revised):
    tiles = revised / "tiles"
    tiles.mkdir(parents=True)
    overview = read_mesh(snapshot.overview)
    updates, notes = {}, {}
    for key in sorted(keys):
        blob = snapshot.detail(key)
        detail, far, notes[key] = rebuild(key, snapshot.jobs[key], field=snapshot.field,
                                         models=snapshot.models, current=read_mesh(blob),
                                         overview=overview)
        updates.update(far)
        (tiles / (key + ".glb")).write_bytes(replace_mesh(blob, detail))
        print(f"{key} · {len(notes[key])} groups", flush=True)
    (revised / OVERVIEW).write_bytes(replace_mesh(snapshot.overview, updates))
    return notes


def _row(meta):
    return {k: meta[k] for k in ("name", "slug", "origin", "bounds", "source_sha256")}


def _pack_tile(revised, root, key, *, slug=SLUG, variants=VARIANTS):
    source = (revised / "tiles" / (key + ".glb")).read_bytes()
    raw, info, _, residuals = pack_tiles.bake(source)
    name = slug + "/" + key + ".ktile"
    for variant in variants:
        payload = raw + residuals if variant.startswith("exact") else raw
        codec = framing.ZSTD if variant.endswith("zstd") else framing.ZLIB
        tile = framing.packet(payload, codec)
        if framing.unpack(tile) != payload:
            raise ValueError(f"invalid roundtrip for {key}")
        (root / variant / name).write_bytes(tile)
    return dict(slug=slug, name=name, source_sha256=sha256(source).hexdigest(),
                origin=info["origin"], bounds=info["bounds"])


def pack_preview(snapshot, prior, *, root, revised, keys):
    old = json.loads((prior / "packing.json").read_bytes())
    rows = {tile["name"]: tile for tile in old["tiles"] if tile["slug"] == SLUG}
    # The native baker accepts an absolute map directory in place of a slug.
    far, _ = pack_overview.build_overview(revised.resolve())
    for variant in VARIANTS:
        folder = root / variant / SLUG
        folder.mkdir(parents=True)
        (folder / "overview.ktile").write_bytes(far)
    index = []
    for key, meta in sorted(snapshot.tiles.items()):
        name = SLUG + "/" + key + ".ktile"
        row = rows[name]
        if meta["sha256"] != row["source_sha256"]:
            raise ValueError(f"pack and GLB disagree for {key}")
        if key in keys:
            index.append(_pack_tile(revised, root, key))
            continue
        for variant in VARIANTS:
            shutil.copyfile(prior / variant / name, root / variant / name)
        index.append(_row(row))
    basemap = Path("basemaps") / (SLUG + ".kbm")
    if (prior / basemap).is_file():
        (root / basemap.parent).mkdir()
        shutil.copyfile(prior / basemap, root / basemap)
    write_json(root / "packing.json", {"tiles": index})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoint", type=Path, required=True, help="directory containing prepass.json")
    parser.add_argument("--source", type=Path, required=True, help="map directory containing manifest.json")
    parser.add_argument("--out", type=Path, required=True, help="new output directory")
    parser.add_argument("--pack", type=Path, help="also build a preview from this Erangel pack")
    args = parser.parse_args()
    snapshot = Snapshot(args.checkpoint, args.source)
    if args.pack and snapshot.slug != SLUG:
        parser.error("preview geometry is calibrated for Erangel only")
    report = snapshot.inspect()
    args.out.mkdir(parents=True, exist_ok=False)
    write_json(args.out / "inspection.json", dict(map=snapshot.slug, tiles=len(snapshot.tiles), groups=report))
    print(snapshot.slug, len(snapshot.tiles), Counter(r["proposal"] for r in report), flush=True)
    if not args.pack:
        return
    keys = {r["tile"] for r in report if r["proposal"]}
    if not keys:
        parser.error("no supported bridge or harbour groups")
    revised = args.out / "models"
    notes = revise(snapshot, keys, revised)
    write_json(args.out / "changes.json", notes)
    write_comparison(snapshot.source, revised, args.out / "compare.html")
    pack_preview(snapshot, args.pack, root=args.out / "map3d", revised=revised, keys=keys)


if __name__ == "__main__":
    main()

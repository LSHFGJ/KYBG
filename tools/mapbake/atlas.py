"""Check all source tiles, rebuild supported groups and write a new ten-map pack.

Use the engine environment with its root and native_poc on PYTHONPATH.
Inputs are read-only. No download, viewer settings change or installation.
"""
import argparse
from pathlib import Path

from bake import write_json
from batch import regenerate
from panels import complete
from publish import MAPS, finish, index, verify_sources, write_map
from review import render_index, review_map
from snapshot import Snapshot


def checkpoint(root, slug):
    # Accept either a per-map snapshot or an unambiguous native checkpoint.
    folder = root / slug
    if (folder / "prepass.json").is_file():
        return folder
    matches = list(root.glob(f"{slug}-*/native/prepass.json"))
    if len(matches) != 1:
        raise ValueError(f"expected one native checkpoint for {slug}, got {len(matches)}")
    return matches[0].parent


def build_map(options, rows, slug):
    source = options.source / slug
    snapshot = Snapshot(checkpoint(options.checkpoints, slug), source)
    if snapshot.slug != slug:
        raise ValueError(f"wrong map in {source}")
    verify_sources(snapshot, rows)
    folder = options.out / slug
    changes = regenerate(snapshot, folder, workers=options.workers)
    complete(snapshot, folder / "models", changes)
    write_json(folder / "changes.json", changes)
    write_map(snapshot, rows, folder / "models", original=options.pack,
              output=options.out / "map3d", workers=options.workers)
    return review_map(snapshot, folder, changes, workers=options.workers)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoints", type=Path, required=True, help="map checkpoint parent")
    parser.add_argument("--source", type=Path, required=True, help="parent of the source GLB maps")
    parser.add_argument("--pack", type=Path, required=True, help="matching original four-variant pack")
    parser.add_argument("--out", type=Path, required=True, help="new pack and review directory")
    parser.add_argument("--workers", type=int, default=4)
    options = parser.parse_args()
    if options.workers < 1:
        parser.error("workers must be positive")
    rows = index(options.pack)
    options.out.mkdir(parents=True, exist_ok=False)
    maps = [build_map(options, rows, slug) for slug in MAPS]
    render_index(options.out, maps)
    # The manifest is the last output, so an interrupted run is not selectable.
    finish(rows, options.pack, options.out / "map3d")


if __name__ == "__main__":
    main()

"""Check all source tiles, rebuild supported groups and write a new ten-map pack.

Use the engine environment with its root and native_poc on PYTHONPATH.
Inputs are read-only. No download, viewer settings change or installation.
"""
import argparse
from pathlib import Path

import output_budget as storage
from bake import write_json
from batch import regenerate
from landmarks import read_places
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
    with storage.limits(options):
        return _build_map(options, rows, slug)


def _build_map(options, rows, slug):
    source = options.source / slug
    snapshot = Snapshot(checkpoint(options.checkpoints, slug), source)
    if snapshot.slug != slug:
        raise ValueError(f"wrong map in {source}")
    places = ()
    if getattr(options, "places", None):
        places = read_places(options.places / slug / "places.json", snapshot.manifest["extent_m"])
    verify_sources(snapshot, rows)
    folder = options.out / slug
    changes = regenerate(snapshot, folder, workers=options.workers)
    complete(snapshot, folder / "models", changes)
    write_json(folder / "changes.json", changes)
    write_map(snapshot, rows, folder / "models", original=options.pack,
              output=options.out / "map3d", workers=options.workers)
    return review_map(snapshot, folder, changes, workers=options.workers, places=places)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--checkpoints", type=Path, required=True, help="map checkpoint parent")
    parser.add_argument("--source", type=Path, required=True, help="parent of the source GLB maps")
    parser.add_argument("--pack", type=Path, required=True, help="matching original four-variant pack")
    parser.add_argument("--places", type=Path, help="optional parent of <map>/places.json for location search")
    parser.add_argument("--out", type=Path, required=True, help="new pack and review directory")
    parser.add_argument("--workers", type=int, default=4)
    storage.add_arguments(parser)
    options = parser.parse_args()
    if options.workers < 1:
        parser.error("workers must be positive")
    with storage.limits(options) as budget:
        rows = index(options.pack)
        # The existing tiles alone are a conservative first estimate, before
        # adding revised GLBs, comparisons and the final pack index.
        budget.check(sum(path.stat().st_size for path in options.pack.glob("*/*/*.ktile")))
        options.out.mkdir(parents=True, exist_ok=False)
        maps = [build_map(options, rows, slug) for slug in MAPS]
        render_index(options.out, maps)
        finish(rows, options.pack, options.out / "map3d")


if __name__ == "__main__":
    main()

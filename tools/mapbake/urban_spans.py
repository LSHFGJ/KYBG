"""Keep the Rondo waterfront and the crossing independent of each other's floors."""
from collections import Counter

import numpy as np

import bay_bridge
from mesh_io import read_mesh
import waterfront_shore


def _split(parts):
    crossing, bank = [], []
    for p in parts:
        (crossing if p["name"] in bay_bridge.COUNTS else bank).append(p)
    return crossing, bank


def matches(slug, parts):
    if slug != "rondo" or len(parts) != 239:
        return False
    crossing, bank = _split(parts)
    # Snapshot inspection has no vertical bounds. Shore validation runs on
    # the full placements when the matching tile is reconstructed.
    expected = {name: spec[0] for name, spec in waterfront_shore.SPECS.items()}
    return bay_bridge.matches(crossing) and Counter(p["name"] for p in bank) == expected


def build(parts, old, field, *, existing=None):
    if not old or not matches("rondo", parts):
        return None
    crossing, bank = _split(parts)
    road = bay_bridge.build(crossing, field)
    shore = waterfront_shore.build(bank, field, existing=existing)
    if not road or not shore:
        return None
    return {key: np.concatenate([d[key] for d in (road, shore) if key in d])
            for key in sorted(road.keys() | shore.keys())}


def confirm(snapshot, changes, overview):
    """The original crossing road is retained by a different tile owner."""
    if not any(r["kind"] == "urban_span" for group in changes.values() for r in group):
        return
    original = read_mesh(snapshot.detail("27_24"))
    for faces in (original.get("deck_0"), overview.get("City_27_24")):
        if faces is None or not bay_bridge.crosses(faces):
            raise ValueError("missing Rondo intersection at the south bank")

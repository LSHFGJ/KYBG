"""Keep the replay viewer's floor numbers in step with removed storeys."""
from collections import defaultdict

import numpy as np


# Only these rules remove an entire storey generated from a neighbouring prop.
# Split plates, mezzanines, stairs and underground levels retain their numbering.
FULL_PLATES = {
    "alpine_floor", "attic_floor", "baltic_floor", "beam_floor", "courtyard_floor", "desert_floor",
    "mill_floor", "shelf_floor", "warehouse_floor", "winter_floor",
}


def _removed(kind, old, fresh):
    if kind == "tenement_floor":
        # The reduced plate represents the prop itself, not another storey.
        return {1} if not np.array_equal(old["slab_1"], fresh["slab_1"]) else set()
    if kind not in FULL_PLATES:
        return set()
    levels = {int(k[5:]) for k in old.keys() - fresh.keys() if k.startswith("slab_")}
    return {level for level in levels if level > 0}


def realign(kind, old, fresh):
    removed = _removed(kind, old, fresh)
    if not removed:
        return fresh
    by_layer = defaultdict(list)
    for key, faces in fresh.items():
        role, suffix = key.rsplit("_", 1)
        original = int(suffix)
        level = original - sum(i <= original for i in removed)
        by_layer[f"{role}_{level}"].append(faces)
    return {k: v[0] if len(v) == 1 else np.concatenate(v) for k, v in by_layer.items()}

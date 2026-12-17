"""Replace a split roof only when every contributing owner can be verified."""
from collections import defaultdict
from dataclasses import dataclass, field

import numpy as np

import bungalow_wings
import jungle_houses
from forms import Mesh
from pitched import _clean, _clip
from roof_frames import FrameIndex


@dataclass
class Plan:
    houses: dict = field(default_factory=dict)
    retired: dict = field(default_factory=dict)
    approved: dict = field(default_factory=dict)
    frames: FrameIndex | None = None

    def support(self, kind, parts, layers):
        if self.frames is None or not layers:
            return layers
        return self.frames.attach(kind, parts, layers)


def include_frames(snapshot, plans, keys):
    if snapshot.slug != "sanhok":
        return
    frames = FrameIndex(snapshot)
    for key in keys:
        plans.setdefault(key, Plan()).frames = frames


def _index(snapshot):
    parents = {}
    for key, job in snapshot.jobs.items():
        for family in job.get("families", ()):
            members = frozenset(family)
            if not parents.keys().isdisjoint(members):
                raise ValueError(f"multiple family assignments in {key}")
            parents.update(dict.fromkeys(members, (key, members)))
    return parents


def _members(parts, parents, owner):
    anchor = parts[0]["key"]
    if parents.get(anchor) != (owner, frozenset([anchor])):
        return None
    keys = {p["key"] for p in parts[1:]}
    affected = {parents[k] for k in keys if k in parents}
    if any(not family <= keys for _, family in affected):
        return None
    return affected


def schedule(snapshot):
    """Inspect all members before workers start. Mixed groups stay untouched."""
    if snapshot.slug != "sanhok":
        return {}
    parents = _index(snapshot)
    jobs = defaultdict(Plan)
    assigned = set()
    for key, parts in jungle_houses.collect(snapshot):
        groups = _members(parts, parents, key)
        if not groups or not assigned.isdisjoint(groups):
            continue
        surveyed = jungle_houses.survey(parts, snapshot.field)
        if not surveyed:
            continue
        jobs[key].houses[parts[0]["key"]] = (parts, surveyed)
        for owner, family in groups:
            jobs[owner].retired[family] = parts[0]
        assigned.update(groups)
    for owner, members in bungalow_wings.collect(snapshot):
        if (owner, members) in assigned:
            raise ValueError(f"overlapping roof assignments in {owner}")
        jobs[owner].approved[members] = "bungalow_wing"
    return dict(jobs)


def lower_walls(base, old):
    """Keep the measured wall runs, including openings, up to the tie height."""
    frame = Mesh(base)
    x, z, _, east, south, floor = base["local_bounds_m"]
    kept = {}
    for name, faces in old.items():
        if not name.startswith("wall_"):
            continue
        local = (faces - frame.origin) @ np.linalg.inv(frame.basis)
        if local[:, :, 1].min() > floor + .65:
            continue
        for axis, low, high in ((0, x, east), (2, z, south), (1, floor-.02, 4.3)):
            local = _clip(local, local[:, :, axis]-low)
            local = _clip(local, high-local[:, :, axis])
        # Three exterior stairs share the open southeast porch. The six
        # lower perimeter beams turn the corner at local (3.8, 3.0).
        west = _clip(local, 4.1-local[:, :, 0])
        east_side = _clip(local, local[:, :, 0]-4.1)
        north = _clip(east_side, 3.2-east_side[:, :, 2])
        local = np.concatenate((west, north))
        clipped = _clean(frame.world(local))
        if len(clipped):
            kept[name] = clipped
    return kept


def replace(house, original):
    parts, measured = house
    fresh = jungle_houses.restore(parts, original, None, measured=measured)
    if not fresh or "roof_0" not in original:
        raise ValueError(f"unverified raised base at {parts[0]['key']}")
    # This original 'roof' caps the foundation. Keep it visible in cutaway.
    kept = original.copy()
    floor = kept.pop("roof_0")
    kept["slab_0"] = np.concatenate([kept["slab_0"], floor]) if "slab_0" in kept else floor
    for name, faces in fresh.items():
        kept[name] = np.concatenate([kept[name], faces]) if name in kept else faces
    return kept

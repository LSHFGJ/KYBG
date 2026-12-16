"""Disentangle Rondo canal bridges from adjacent garden walls and paving."""
from collections import defaultdict

import numpy as np
from engine.solids import footprint

import channel_spans as channel
from forms import prism
from junction_spans import PARASOL, SIDEWALK, _props
from port_slabs import _engine
from survey import heights

# None of these wall profiles contains a door. Do not generalise the prefix.
WALLS = {"SM_NE_Yugarden_Wall_01_" + suffix for suffix in ("a", "b03", "c", "c02", "Start")}
PAVING = {"SM_Tiger_Temple_Floor_stone", "SM_Neon_YuGarden_floor_exterior_Corner"}
BANKS = {"SM_NE_Wharf_Dike_01", "SM_NE_Wharf_Dike_02"}
REGENERATE = {"SM_NE_Stadium_SquareStructure_02", "NE_HS_Campsite_02", "SM_NE_Stall"}
NEIGHBOURS = WALLS | PAVING | BANKS | REGENERATE | {SIDEWALK, PARASOL}
LANE_HALF_WIDTH = 2.3


def matches(slug, parts):
    if slug != "rondo" or not 4 <= len(parts) <= 34:
        return False
    bridge = [p for p in parts if p["name"] in channel.LIMITS]
    if not bridge or not channel.matches(slug, bridge):
        return False
    extra = {p["name"] for p in parts} - channel.LIMITS.keys()
    return bool(extra) and extra <= NEIGHBOURS


def _bank_piece(part, field):
    name = part["name"]
    if name in REGENERATE:
        return _engine([part], field)
    if name in (PARASOL, SIDEWALK):
        return _props([part])
    plan = footprint(part)
    low, high = part["vertical_bounds_m"]
    if plan.is_empty or not .1 < high - low < 7.:
        return None
    layer = "slab_0" if name in PAVING else "wall_0"
    return {layer: prism(plan, bottom=low, top=high)}


def _banks(parts, field):
    layers = defaultdict(list)
    for part in parts:
        meshes = _bank_piece(part, field)
        if not meshes or not all(len(v) for v in meshes.values()):
            return None
        for layer, faces in meshes.items():
            layers[layer].append(faces)
    return {key: np.concatenate(rows) for key, rows in layers.items()}


def clear(profile, road, neighbours):
    """Reject any competing mass within the central route, including vertical faces."""
    delta = np.concatenate(list(neighbours.values()))
    offsets = delta[:, :, ::2] - profile.origin
    side = offsets @ (profile.axis[::-1] * [1., -1.])
    along = offsets @ profile.axis
    stations = (road[:, :, ::2] - profile.origin) @ profile.axis
    lo, hi = stations.min()+.05, stations.max()-.05
    inside = ((along.min(1) < hi) & (along.max(1) > lo) &
              (side.min(1) < LANE_HALF_WIDTH) & (side.max(1) > -LANE_HALF_WIDTH))
    if not inside.any():
        return True
    probe = along[inside].mean(axis=1).clip(lo, hi)
    points = profile.origin + probe[:, None]*profile.axis
    top = heights(road, points)
    y = delta[inside, :, 1]
    return np.all(np.isfinite(top)) and not np.any((y.max(1) > top-.03) & (y.min(1) < top+3.))


def _include_banks(spans, banks):
    for name, faces in banks.items():
        spans[name] = np.concatenate([spans[name], faces]) if name in spans else faces
    return spans


def build(parts, old, field):
    if not matches("rondo", parts) or not old:
        return None
    bridge = [p for p in parts if p["name"] in channel.LIMITS]
    spans = channel.build(bridge, old, field)
    if not spans:
        return None
    profile = channel._profile(bridge, *channel._layout(bridge))
    banks = _banks([p for p in parts if p["name"] in NEIGHBOURS], field)
    if not banks or not clear(profile, spans["deck_0"], banks):
        return None
    return _include_banks(spans, banks)

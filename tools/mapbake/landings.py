"""Keep the terrain and existing stairs at surveyed bridge approaches in both views."""
import numpy as np
from tiled_pipeline.resources import TILE

from lucerne_spans import AXES
from mesh_io import read_mesh
from survey import EMPTY, heights

SPAN_TYPES = {
    "town_span", "lucerne_span", "city_span", "minor_span",
    "mid_span", "short_span", "west_span", "village_span",
    "castle_span", "forklift_span", "outer_span", "north_span",
    "construction_span", "work_span", "wide_span", "causeway", "urban_span",
    "canal_span", "curve_span", "east_span", "winter_span", "junction_span",
    "channel_span", "garden_span", "quarry_span",
}
CONTACT_M = .35
DROP_M = .25
# The three measured flights are up to 2.72 m long and 4.58 m wide.
FLIGHT_LENGTH_M = 2.8
FLIGHT_HALF_WIDTH_M = 2.35
FLIGHT_DROP_M = 2.1


def _local_heights(faces, points):
    plan = faces[:, :, ::2]
    touches = np.all((plan.max(1) >= points.min(0)) & (plan.min(1) <= points.max(0)), axis=1)
    return heights(faces[touches], points)


def approach_terrain(ground, coarse, deck):
    """The baker shares all border nodes across LODs. Reuse the dense tile only
    when a coarse triangle obscures the deck or leaves its bank suspended.
    """
    points = np.unique(deck.reshape(-1, 3)[:, ::2], axis=0)
    top = heights(deck, points)
    high = _local_heights(ground, points)
    low = _local_heights(coarse, points)
    joint = np.isfinite(high) & np.isfinite(top) & np.isfinite(low)
    contact = np.flatnonzero(joint)[np.abs(high[joint] - top[joint]) < CONTACT_M]
    if np.any((low[contact] >= top[contact]) | (low[contact] < high[contact]-DROP_M)):
        return ground
    return None


def stairs(faces):
    """Reuse the actual stair treads. The old skyline omitted these components."""
    take = np.zeros(len(faces), dtype=bool)
    for axis in AXES.values():
        for i, connected in enumerate(axis.grounded):
            if connected:
                continue
            end = axis.origin + axis.ends[i]*axis.direction
            local = faces[:, :, ::2] - end
            offset = (local @ axis.direction) * (1 if i else -1)
            width = np.abs(local @ axis.side)
            drop = axis.floor[i] - faces[:, :, 1]
            within = (offset >= -.02) & (offset <= FLIGHT_LENGTH_M) & (width <= FLIGHT_HALF_WIDTH_M)
            take |= (within & (drop >= -.02) & (drop < FLIGHT_DROP_M)).all(axis=1)
    return faces[take]


def _covered_tiles(origin, deck):
    # The group owner can differ from the tile containing either approach.
    vertices = deck.reshape(-1, 3)[:, ::2]
    cells = np.unique(np.floor((vertices-origin)/TILE).astype(int), axis=0)
    return [f"{x}_{z}" for x, z in cells]


def _spans(reports, decks):
    low = decks.min(axis=1)
    high = decks.max(axis=1)
    for report in reports:
        if report["kind"] not in SPAN_TYPES:
            continue
        a, b = np.reshape(report["bounds_m"], (2, 3))
        local = (low <= b+.01) & (high >= a-.01)
        if np.any(local.all(axis=1)):
            yield decks[local.all(axis=1)]


def connect(snapshot, key, reports, *, detail, decks, overview, updates):
    kinds = [row["kind"] for row in reports]
    if SPAN_TYPES.isdisjoint(kinds):
        return
    if "lucerne_span" in kinds:
        steps = stairs(detail.get("stair_0", EMPTY))
        if len(steps):
            city = "City_" + key
            updates[city] = np.concatenate([updates[city], steps])
    for deck in _spans(reports, decks):
        for owner in _covered_tiles(snapshot.field.origin, deck):
            low = "Low_" + owner
            if low not in overview or low in updates:
                continue
            source = detail if owner == key else read_mesh(snapshot.detail(owner))
            refined = approach_terrain(source["Ground"], overview[low], deck)
            if refined is not None:
                updates[low] = refined

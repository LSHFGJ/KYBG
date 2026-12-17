"""Match independent upper bridge supports and protect the surveyed road below."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon

from forms import prism
import long_spans
import minor_crossings as lower
import wide_columns

NAME = "SM_Tiger_Bridge_Big_Pillar_02"
BOUNDS = (-3.17, -17.36, -60.64, 5.33, 17.36, -7.11)
WEST = (-.8128, .5826, -.5826, -.8128)
EAST = (.0493, .9988, -.9988, .0493)
STATIONS = (-11.60, 35.31, 82.01, 134.51, 187.10)
# The pier outline breaks at +/-4.30 m. Use that inner width, including the
# guard margins, and an approximate lintel 4.5 m above the level deck.
HALF_WIDTH = 4.30
SILL = lower.ROTATED_HEIGHT - .90
LINTEL = lower.ROTATED_HEIGHT + 4.50


def _frame(part, axes, height):
    return (part["name"] == NAME and abs(part["origin_height_m"] - height) < .03
            and np.allclose(part["local_bounds_m"], BOUNDS, atol=.03, rtol=0)
            and np.allclose(part["transform"][:4], axes, atol=.001, rtol=0))


def crosses(part):
    if not _frame(part, WEST, 29.5):
        return False
    delta = np.subtract(part["transform"][4:], lower.ROTATED_ORIGIN)
    station = delta @ lower.ROTATED_AXIS
    return (abs(delta @ lower.ROTATED_SIDE) < .4
            and min(abs(station - x) for x in STATIONS) < .15)


def opening(part):
    if not crosses(part) or len(part["outlines"]) != 1:
        raise ValueError("unexpected lower road pier")
    base = np.array(lower.ROTATED_ORIGIN)
    side = np.array(lower.ROTATED_SIDE) * HALF_WIDTH
    axis = np.array(lower.ROTATED_AXIS)
    start, end = base - 25 * axis, base + 210 * axis
    passage = Polygon([start-side, start+side, end+side, end-side])
    outline = Polygon(part["outlines"][0])
    middle = outline.intersection(passage)
    sides = outline.difference(passage)
    if sides.geom_type != "MultiPolygon" or len(sides.geoms) != 2 or middle.area < 70:
        raise ValueError("unexpected pier shoulders")
    low = part["origin_height_m"] + part["local_bounds_m"][2]
    high = part["origin_height_m"] + part["local_bounds_m"][5]
    return np.concatenate([prism(sides, bottom=low, top=high),
                           prism(middle, bottom=low, top=SILL),
                           prism(middle, bottom=LINTEL, top=high)])


def split(nodes, uids):
    keep, selected = [], []
    for node in nodes:
        source = node.get("audit", {}).get("source")
        if source in uids and node["role"] == "wall" and node["group"] == "blocks":
            selected.append(node)
        else:
            keep.append(node)
    found = Counter(n["audit"]["source"] for n in selected)
    if found != Counter(set(uids)):
        raise ValueError("missing or duplicate independent pier")
    return keep, selected


def profiles(instances, edits, piers):
    """Only alter independent supports after their corresponding decks were built."""
    _, reports, _, horizons = edits
    fitted = wide_columns.for_spans(instances, reports, horizons)
    keys = set(piers) | fitted.keys()
    parts = {p["key"]: p for p in instances if p["key"] in keys}
    for key in piers:
        if crosses(parts[key]):
            fitted[key] = opening(parts[key])
    return parts, fitted, "bridge_piers" if piers else "fork_columns"


def _on_span(part):
    # Stations are in each upper span's own longitudinal frame.
    anchor = np.asarray(part["transform"][4:])
    axes = part["transform"][:2]
    for origin, stations in long_spans.PIER_STATIONS.items():
        for distance in stations:
            point = np.add(origin, np.multiply(distance, axes))
            if np.linalg.norm(point - anchor) < 1.5:
                return origin, distance
    return None


def _candidates(snapshot):
    for owner in ("6_14", "5_15", "16_10", "16_11"):
        for uid, row in snapshot.jobs.get(owner, {}).get("instances", ()):
            model = snapshot.models[row[0]]
            if model["name"] != NAME:
                continue
            part = dict(name=NAME, transform=row[1:7], local_bounds_m=model["bbox"],
                        origin_height_m=row[7])
            if _frame(part, WEST, 29.5) or _frame(part, EAST, 16.75):
                yield owner, uid, part


def plan(snapshot):
    """Require both complete support sets. Confirm the deck builds before publishing."""
    if snapshot.slug != "taego":
        return {}
    result, found, cuts = {}, set(), 0
    for owner, uid, part in _candidates(snapshot):
        station = _on_span(part)
        if station is None or station in found:
            return {}
        found.add(station)
        result.setdefault(owner, set()).add(uid)
        cuts += crosses(part)
    expected = sum(len(values) for values in long_spans.PIER_STATIONS.values())
    if len(found) != expected or cuts != len(STATIONS):
        return {}
    return result


def confirm(owners, changes):
    if not owners:
        return
    west = {item["kind"] for item in changes.get("6_14", ())}
    east = {item["kind"] for item in changes.get("16_11", ())}
    if not {"minor_span", "long_span"} <= west or "long_span" not in east:
        raise ValueError("bridge pier replacements require all surveyed decks")

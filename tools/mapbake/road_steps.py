"""Measure height discontinuities between original road polygons, across tile owners."""
from collections import defaultdict
from functools import lru_cache

import numpy as np
from shapely.geometry import Point, Polygon

from mesh_io import read_mesh
from survey import EMPTY, heights

MIN_EDGE = 2.
INSET = .24
MAX_STEP = 1.5


def _read(snapshot, revised, key):
    path = revised / "tiles" / (key + ".glb")
    return read_mesh(path.read_bytes() if path.exists() else snapshot.detail(key))


def segments(plan):
    # Placements are stored in centimetres. Neighbouring exporters may serialize
    # the same endpoint with different trailing floating-point digits.
    points = [(round(x, 3), round(z, 3)) for x, z in plan.exterior.coords]
    for a, b in zip(points, points[1:]):
        if np.linalg.norm(np.subtract(a, b)) >= MIN_EDGE:
            yield tuple(sorted((a, b)))


def _edges(jobs):
    count, edges = 0, defaultdict(list)
    for key, job in jobs.items():
        for index, ring in enumerate(job.get("decks", ())):
            count += 1
            plan = Polygon(ring)
            if not plan.is_valid:
                continue
            for edge in segments(plan):
                edges[edge].append((key, index, plan))
    return count, edges


def _probes(edge, pair):
    points = np.linspace(*edge, 5)[1:-1]
    normal = (points[-1] - points[0])[::-1] * [-1., 1.]
    normal *= INSET / np.linalg.norm(normal)
    left, right = pair[0][2], pair[1][2]
    if not left.contains(Point(points[1]+normal)):
        normal *= -1
    sides = points+normal, points-normal
    if not all(plan.contains(Point(p)) for plan, row in zip((left, right), sides) for p in row):
        return None
    return sides


def _surface(layers, probes):
    deck = heights(layers.get("deck_0", EMPTY), probes)
    on_deck = np.isfinite(deck)
    if on_deck.all():
        return deck, on_deck
    # A spline may end cleanly on the ground without a separate bridge surface.
    ground = heights(layers.get("Ground", EMPTY), probes)
    return np.where(on_deck, deck, ground), on_deck


def _source(on_deck):
    if on_deck.all():
        return "deck"
    return "deck and ground" if on_deck.any() else "ground"


def _lead(edge, pair, readings):
    (owner, first, _), (other, second, _) = pair
    a, b = readings[0][0], readings[1][0]
    valid = np.isfinite(a) & np.isfinite(b)
    status = "context"
    levels = []
    reason = f"Not enough paired surfaces at a road edge shared with {other}."
    if valid.sum() >= 2:
        step = np.median(abs(a[valid]-b[valid]))
        if step <= MAX_STEP:
            return None
        status = "review"
        levels = [round(float(np.median(v[valid])), 2) for v in (a, b)]
        left, right = (_source(on_deck[valid]) for _, on_deck in readings)
        reason = (f"A {step:.1f} m step across a road edge shared with {other}. "
                  f"Median elevations are {left} {levels[0]:.1f} m and {right} {levels[1]:.1f} m.")
    x, z = np.mean(edge, axis=0)
    return dict(tile=owner, uid=f"{owner}/deck/{first}-{other}/{second}@{x:.2f},{z:.2f}",
                kind="road step", model="Road surface", status=status, reason=reason, levels_m=levels,
                x=round(float(x), 2), z=round(float(z), 2))


def inspect_steps(snapshot, revised):
    """Compare three pairs of samples per unique shared edge with a deck hit."""
    @lru_cache(maxsize=4)
    def tile(key):
        return _read(snapshot, revised, key)

    count, edges = _edges(snapshot.jobs)
    checked, leads = 0, []
    for edge, pair in edges.items():
        if len(pair) != 2:
            continue
        probes = _probes(edge, pair)
        if probes is None:
            continue
        readings = [_surface(tile(p[0]), points) for p, points in zip(pair, probes)]
        if not any(on_deck.any() for _, on_deck in readings):
            continue
        checked += 1
        lead = _lead(edge, pair, readings)
        if lead is not None:
            leads.append(lead)
    tile.cache_clear()
    return dict(rings=count, checked=checked, leads=leads)

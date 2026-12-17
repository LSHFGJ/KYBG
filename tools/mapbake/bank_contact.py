"""Check whether a missing Rondo end panel already terminates on the bank."""
from collections import defaultdict
from functools import lru_cache, partial

import numpy as np
from shapely import (Polygon, STRtree, area, convex_hull, get_coordinates, intersection,
                     multipoints, polygons, union_all)

from forms import clip_polygon
from neighbours import Neighbours
from road_steps import _read
from survey import EMPTY, heights
from town_spans import BOUNDS, L04


# L04 extends back from its pivot onto land. Follow each lane inwards
# past the pivot to require a real connection to the adjoining span.
END_FROM, _, _, _, _, DECK_HEIGHT = BOUNDS[L04]
STEP = .10
INSIDE = 5.
HALF_ROAD = 2.4
LANES = np.linspace(-HALF_ROAD, HALF_ROAD, 13)
HEADROOM = 2.4
PAVING = ('Ground', 'deck_0')
HEIGHT_BAND = .069
PLAN_GRID = .000001
MAX_VOID_AREA = .0001
MAX_STEP = .14
MAX_JOINT = .25
MAX_HEIGHT_DELTA = 2.
MIN_LANDING = 2.
MAX_GRADE = .55
NORMAL_SCALE = .65
SCALE_TOLERANCE = .01


def _route(row):
    matrix = np.asarray(row[1:5], dtype=float).reshape(2, 2)
    axes = matrix / NORMAL_SCALE
    if not np.allclose(axes @ axes.T, np.eye(2), atol=SCALE_TOLERANCE, rtol=0):
        return None
    stations = np.arange(END_FROM * NORMAL_SCALE, INSIDE, STEP)
    centers = np.asarray(row[5:7]) + stations[:, None] * axes[0]
    return centers[None, :, :] + LANES[:, None, None] * axes[1]


def _continuous(ground, deck, level):
    on = np.isfinite(deck)
    start = int(on.argmax())
    if not start or not on[start:].all() or (len(on)-start)*STEP < MIN_LANDING:
        return False
    if not np.isfinite(ground[:start]).all():
        return False
    if np.max(abs(deck[start:]-level)) > MAX_HEIGHT_DELTA:
        return False
    if np.any(ground[start:] > deck[start:] + MAX_JOINT):
        return False
    if abs(ground[start-1]-deck[start]) > MAX_STEP:
        return False
    return all(np.all(abs(np.diff(s)) <= STEP*MAX_GRADE) for s in (ground[:start], deck[start:]))


def _inside(faces, bounds):
    if not len(faces):
        return EMPTY
    xz = faces[:, :, ::2]
    mask = (xz.min(axis=1) <= bounds[2:]) & (xz.max(axis=1) >= bounds[:2])
    return faces[mask.all(axis=1)]


def _reference(route, levels):
    """Triangulate adjacent profiles so the expected road height varies locally."""
    points = np.stack((route[:, :, 0], levels, route[:, :, 1]), axis=2)
    nw, ne = points[:-1, :-1], points[:-1, 1:]
    sw, se = points[1:, :-1], points[1:, 1:]
    return np.stack((nw, ne, se, se, sw, nw), axis=2).reshape(-1, 3, 3)


def _normals(faces):
    a, b, c = faces.transpose(1, 0, 2)
    return np.cross(b-a, c-a)


def _height_at(faces, points):
    normal = _normals(faces)
    tilt = normal[:, ::2]/normal[:, 1, None]
    return faces[:, 0, 1] - np.sum(tilt*(points-faces[:, 0, ::2]), axis=1)


def _intrudes(face, reference):
    """Clip a face to the road triangle in horizontal barycentric coordinates."""
    basis = reference[1:] - reference[0]
    local = face - reference[0]
    weights = np.linalg.solve(basis[:, ::2].T, local[:, ::2].T).T
    delta = local[:, 1] - weights @ basis[:, 1]
    # The last coordinate stays affine even when a vertical wall projects
    # to a line. Only heights inside the shared footprint can obstruct it.
    poly = np.column_stack((weights, delta))
    poly = clip_polygon(poly, -poly[:, 0])
    poly = clip_polygon(poly, -poly[:, 1])
    poly = clip_polygon(poly, poly[:, :2].sum(axis=1) - 1)
    if not len(poly):
        return True  # The spatial index reported contact. Retain ambiguous cases.
    return poly[:, 2].min() < HEADROOM and poly[:, 2].max() > MAX_STEP


def _clear_of_edges(index, reference, faces):
    if not len(faces):
        return True
    # Walls and the deck fascia can project to a single line.
    plans = convex_hull(multipoints(faces[:, :, ::2]))
    source, road = index.query(plans, predicate='intersects')
    low = reference[road, :, 1].min(axis=1)
    high = reference[road, :, 1].max(axis=1)
    protrudes = faces[source, :, 1].max(axis=1) > low + MAX_STEP
    overhead = faces[source, :, 1].min(axis=1) >= high + HEADROOM
    check = protrudes & ~overhead
    return not any(_intrudes(faces[i], reference[j]) for i, j in zip(source[check], road[check]))


def _contacts(index, reference, faces):
    """Heights are affine inside each overlap. Their extrema occur at its vertices."""
    plans = polygons(faces[:, :, ::2])
    src, ref = index.query(plans, predicate='intersects')
    pieces = intersection(plans[src], index.geometries[ref])
    points, ids = get_coordinates(pieces, return_index=True)
    delta = _height_at(faces[src[ids]], points) - _height_at(reference[ref[ids]], points)
    low = np.full(len(pieces), np.inf)
    high = np.full(len(pieces), -np.inf)
    np.minimum.at(low, ids, delta)
    np.maximum.at(high, ids, delta)
    return pieces, low, high


def _complete(reference, layers):
    index = STRtree(polygons(reference[:, :, ::2]))
    paving = np.concatenate([layers.get(name, EMPTY) for name in PAVING])
    normals = _normals(paving)
    grade = np.linalg.norm(normals[:, ::2], axis=1)
    shallow = np.abs(normals[:, 1]) > 1e-7
    shallow &= grade <= np.abs(normals[:, 1])*MAX_GRADE
    obstacles = [f for name, f in layers.items() if name not in PAVING]
    if not _clear_of_edges(index, reference, np.concatenate([paving[~shallow], *obstacles])):
        return False
    pieces, low, high = _contacts(index, reference, paving[shallow])
    if (high > HEIGHT_BAND).any():
        return False
    # Compare the union with the strip area. Overlapping triangles must not
    # cancel missing regions, and lower terrain must not fill deck holes.
    coverage = union_all(pieces[low >= -HEIGHT_BAND], grid_size=PLAN_GRID)
    expected = area(index.geometries).sum()
    return expected - coverage.area <= MAX_VOID_AREA


def joined(row, layers):
    route = _route(row)
    if route is None:
        return False
    strip = Polygon([route[0, 0], route[-1, 0], route[-1, -1], route[0, -1]])
    local = {k: _inside(v, strip.bounds) for k, v in layers.items()}
    terrain, road = local.get("Ground", EMPTY), local.get("deck_0", EMPTY)
    points = route.reshape(-1, 2)
    ground = heights(terrain, points).reshape(route.shape[:2])
    deck = heights(road, points).reshape(route.shape[:2])
    if not all(_continuous(g, d, row[7]+DECK_HEIGHT) for g, d in zip(ground, deck)):
        return False
    levels = np.where(np.isfinite(deck), deck, ground)
    return _complete(_reference(route, levels), local)


def _local_layers(snapshot, revised):
    index = Neighbours(snapshot, revised)
    grid = np.asarray([snapshot.tiles[k]['bounds_m'] for k in index.keys])
    low = np.minimum(grid[:, :2], index.low)
    high = np.maximum(grid[:, 2:], index.high)
    read = lru_cache(maxsize=4)(partial(_read, snapshot, revised))

    def near(row):
        route = _route(row)
        if route is None:
            return {}
        hits = (high >= route.min(axis=(0, 1))) & (low <= route.max(axis=(0, 1)))
        chunks = defaultdict(list)
        for i in np.flatnonzero(hits.all(axis=1)):
            for name, faces in read(index.keys[i]).items():
                chunks[name].append(faces)
        return {name: np.concatenate(arrays) for name, arrays in chunks.items()}

    return near


def annotate(snapshot, revised, leads):
    """Keep the deck-only measurement visible, including its original profile."""
    near = None
    for lead in leads:
        if (snapshot.slug != "rondo" or lead.get("model") != L04
                or lead["kind"] not in ("deck gap", "deck coverage")):
            yield lead
            continue
        key = lead["tile"]
        row = dict(snapshot.jobs[key]["instances"])[lead["uid"]]
        if near is None:
            near = _local_layers(snapshot, revised)
        if snapshot.models[row[0]]["name"] != L04 or not joined(row, near(row)):
            yield lead
            continue
        detail = "A 4.8 m strip has continuous coverage to the deck and passes the grade and clearance checks. "
        yield dict(lead, status="context", reason=detail + lead["reason"])

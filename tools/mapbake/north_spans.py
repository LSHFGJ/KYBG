"""Keep the two halves of Rondo's northern viaduct on a common centreline."""
from collections import Counter, defaultdict

import numpy as np
from shapely.geometry import Polygon

import city_spans as city
from forms import Mesh, prism
from river_spans import WOOD, _wood

WALL = "NE_Retaining_Wall_04"
BOUNDS = {**city.BOUNDS, WALL: [-3.83, -3.92, -.01, 3.84, 3.97, 11.66],
          WOOD: [-1.77, -1.56, -.02, 1.77, 1.56, 2.08]}
HEIGHT = {WALL: 1.10, WOOD: 16.16, city.PIER: 16.38, city.FLOOR: -2.15}
PIVOTS = np.array([[5373.06, 2333.84], [5747.19, 2267.88]])
LENGTH = np.linalg.norm(PIVOTS[1]-PIVOTS[0])
AXIS = (PIVOTS[1]-PIVOTS[0])/LENGTH
FRAME = np.stack([AXIS, (-AXIS[1], AXIS[0])])
LEVEL = 16.40
WEST = 210.
# The panel cut is shared, not rounded independently to two local yaw angles.
RANGES = (WEST, LENGTH-WEST)
SECTIONS = {
    city.EDGE: [(0, 0)], city.END: [(0, 0)],
    WALL: [(x, z) for x in (6, 134.1, 141.5) for z in (-6.2, 6.2)],
}


def _stations(index):
    extra = {city.FLOOR: [(190, .15)], city.PIER: [(190, .15)]} if not index else {WOOD: [(107.2, 5.9)]}
    spans = [(10 + 40*i, 0.) for i in range(5-index)]
    return {**{k: list(v) for k, v in SECTIONS.items()}, **extra, city.SPAN: spans}


def _alignment(name, basis):
    if name == WALL:
        return np.allclose(np.abs(basis), [[0, 1.61], [1, 0]], atol=.01)
    if name == WOOD:
        return np.allclose(basis, [[-.169, -.986], [.986, -.169]], atol=.01)
    if name == city.FLOOR:
        return np.allclose(basis, [[0, -.807], [.543, 0]], atol=.01)
    return np.allclose(basis, np.eye(2)*(-1 if name == city.END else 1), atol=.01)


def _placed(part, index, stations):
    transform = np.asarray(part["transform"], dtype=float)
    if transform.shape != (6,) or not np.isfinite(transform).all():
        return False
    inverse = FRAME.T * (1 if not index else -1)
    p = (transform[4:]-PIVOTS[index]) @ inverse
    slots = stations[part["name"]]
    i = np.argmin(np.linalg.norm(p-slots, axis=1))
    if np.linalg.norm(p-slots.pop(i)) > .45:
        return False
    return _alignment(part["name"], transform[:4].reshape(2, 2) @ inverse)


def matches(slug, parts):
    if slug != "rondo" or len(parts) not in (13, 15):
        return False
    index = int(len(parts) == 13)
    slots = _stations(index)
    if Counter(p["name"] for p in parts) != {k: len(v) for k, v in slots.items()}:
        return False
    return all(_placed(p, index, slots) for p in parts)


def _valid(part):
    name = part["name"]
    return (np.allclose(part["local_bounds_m"], BOUNDS[name], atol=.03, rtol=0) and
            abs(part["origin_height_m"] - HEIGHT.get(name, LEVEL)) <= .03)


def _terrain(mesh, field, station, *, width):
    points = mesh.world([(station, 0., z) for z in (-width, -8., 0., 8., width)])
    return np.array([field.sample(x, z) for x, _, z in points]) - LEVEL


def _landing(mesh, field):
    # Follow the two banks independently. The road flares at each landward tip.
    last = None
    for x in (-36.15, -32., -26., -20., -14., -8., 0.):
        width = 12.9 if last is None else city.HALF_WIDTH
        terrain = _terrain(mesh, field, x, width=width)
        if not np.isfinite(terrain).all() or terrain.max() > 2.1:
            return False
        if last is None:
            if np.min(terrain) < -3.5:
                return False
            outer = terrain
        heights = .12 - x/36.15 * (outer - .12)
        if last is not None:
            heights = np.maximum(heights, terrain + .06)
        offsets = (-width, -8., 0., 8., width)
        row = [(x, h-city.DEPTH, z) for z, h in zip(offsets, heights)]
        if last is not None:
            for j in range(4):
                mesh.panel([last[j], row[j], row[j+1], last[j+1]], city.DEPTH, role="deck")
        last = row
    return np.max(np.abs(heights - .12)) < .01


def _support(part, field):
    # Retain each individual footprint without joining opposite banks.
    shape = Polygon(part["outlines"][0])
    if not shape.is_valid or not 92 < shape.area < 103:
        raise ValueError("unexpected abutment")
    low, top = part["vertical_bounds_m"]
    ground = [field.sample(*p) for p in shape.exterior.coords]
    if not np.isfinite(ground).all() or min(ground) < low-5:
        raise ValueError("unverified abutment depth")
    bottom = min(low, min(ground)-.08)
    return prism(shape, bottom=bottom, top=top)


def _extra(parts, field, layers):
    for p in parts:
        name = p["name"]
        if name == WALL:
            layers["wall_0"].append(_support(p, field))
        if name == WOOD:
            layers["wall_0"].append(_wood(p, field)["wall_0"])
        if name in (city.PIER, city.FLOOR):
            city._support(p, layers)


def _verified(mesh, field, length):
    points = mesh.world([(x, 0., 0.) for x in np.arange(10., length, 20.)])
    raw = np.array([field.sample(x, z, raw=True) for x, _, z in points])
    return (np.abs(raw-(LEVEL+.12)) < .4).mean() >= .7


def _span(parts, field):
    index = int(len(parts) == 13)
    axis = FRAME * (1 if not index else -1)
    mesh = Mesh(dict(transform=[*axis.ravel(), *PIVOTS[index]], origin_height_m=LEVEL))
    end = RANGES[index]
    if not _verified(mesh, field, end) or not _landing(mesh, field):
        return None
    width = city.HALF_WIDTH
    # Share the ramp's section vertices. A single wide end face can leave
    # cracks after the tile vertices are rounded to single precision.
    cross = (-width, -8., 0., 8., width)
    for first, last in zip(cross, cross[1:]):
        mesh.box((0, .12-city.DEPTH, first), (end, .12, last), role="deck")
    for z in (-width, width-city.EDGE_WIDTH):
        mesh.box((0, -3.01, z), (end, .12, z+city.EDGE_WIDTH))
    layers = defaultdict(list)
    for name in mesh.layers:
        layers[name].append(mesh.faces(name))
    _extra(parts, field, layers)
    return {name: np.concatenate(pieces).astype("<f4") for name, pieces in layers.items()}


def build(parts, old, field):
    if not old or field is None or not matches("rondo", parts) or not all(map(_valid, parts)):
        return None
    try:
        return _span(parts, field)
    except ValueError:
        return None

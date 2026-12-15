"""Simplified Sanhok Savage bridges, in each source part's local frame."""
from collections import defaultdict
from collections import Counter
import math

import numpy as np

from forms import Mesh

ALTERNATE = {"SM_DES_SavageBridge_02b": 2, "SavageBridge_02d": 2}
ENDS = {"SavageBridge01d", "SavageBridge_02d"}
SUPPORT = "SavageBridgeSupport"
ROAD = 2.10
# Measured gap from the seven road groups to the placed pier caps is 0.9–1.1 m.
DECK_DEPTH = 1.15
JOINT = .08


def belongs(name):
    return name == SUPPORT


def _rigid(transform):
    if len(transform) != 6 or not all(math.isfinite(v) for v in transform):
        return False
    a, b, c, d = transform[:4]
    return (abs(a*a + b*b - 1) < .01 and abs(c*c + d*d - 1) < .01
            and abs(a*c + b*d) < .01 and a*d - b*c > .99)


def matches(slug, parts):
    if slug != "sanhok" or not parts:
        return False
    names = {p.get("name") for p in parts}
    first = {"SavageBridge01a", "SavageBridge01b", "SavageBridge01d"}
    second = {"SavageBridge_02b", "SavageBridge_02d"}
    # The two additional complete families have continuous 26 x 67 m
    # footprints, both approach pieces and a shared pivot height.
    counts = Counter(p["name"] for p in parts)
    complete = dict(counts) in (ALTERNATE, {**ALTERNATE, "SM_DES_SavageBridge_02a": 2})
    return (bool(names <= first or names <= second or complete)
            and all(_rigid(p.get("transform", [])) for p in parts))


def _approach(mesh, field, end, *, left, right):
    start = ROAD - DECK_DEPTH
    landing = ROAD
    if field is not None:
        points = mesh.world([(x, 0, end) for x in np.linspace(left, right, 7)[1:-1]])
        landing = float(np.median([field.sample(x, z)-y for x, y, z in points]))
        if not math.isfinite(landing) or abs(landing-ROAD) > 3:
            raise ValueError("ambiguous approach elevation")
    low = landing - DECK_DEPTH
    mesh.panel([(left, start, -JOINT), (right, start, -JOINT),
                (right, low, end+JOINT), (left, low, end+JOINT)], DECK_DEPTH, role="deck")


def _span(part, mesh, field):
    x0, z0, _, x1, z1, high = part["local_bounds_m"]
    # The end-piece roof and DSM agree at pivot + 2.10 m. Adjacent
    # placements share this height, including the road approach.
    left, right = max(x0, 0), min(x1, 26.22)
    end = z1 if part["name"] in ENDS else min(z1, 67.62)
    if part["name"] in ENDS:
        _approach(mesh, field, end, left=left, right=right)
        return
    mesh.box((left, ROAD-DECK_DEPTH, -JOINT),
             (right, ROAD, end+JOINT), role="deck")
    # The source projections show side members; leave the carriageway open.
    n = 4 if high < 25 else 6
    stations = np.linspace(0, end, n+1)
    for x in (left+.35, right-.35):
        mesh.beam((x, high, 0), (x, high, end), .5)
        for z in stations:
            mesh.beam((x, ROAD, z), (x, high, z), .45)
        for lo, hi in zip(stations, stations[1:]):
            mesh.beam((x, ROAD, lo), (x, high, hi), .3)


def _support(part, mesh):
    x0, z0, low, x1, z1, high = part["local_bounds_m"]
    # Two circular details in the projected cap indicate the pier axes.
    mid = (z0+z1)/2
    for x in (-14.05, -6.27):
        mesh.box((x-1.3, low, mid-1.3), (x+1.3, high-2, mid+1.3))
    mesh.box((x0, high-2, z0), (x1, high, z1))


def build(parts, *, field=None):
    if not parts:
        raise ValueError("empty bridge group")
    names = {p["name"] for p in parts}
    if not (matches("sanhok", parts) or names == {SUPPORT}):
        raise ValueError("unsupported bridge group")
    layers = defaultdict(list)
    for part in parts:
        if not _rigid(part["transform"]):
            raise ValueError("unsupported bridge transform")
        mesh = Mesh(part)
        if belongs(part["name"]):
            _support(part, mesh)
        else:
            _span(part, mesh, field)
        for layer in mesh.layers:
            layers[layer].append(mesh.faces(layer))
    return {name: np.concatenate(faces) for name, faces in layers.items()}

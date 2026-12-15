"""Conservative reconstruction of the freestanding Erangel gantry cranes."""
from collections import Counter
import math

import numpy as np
from forms import Mesh

PREFIX = "SM_Baltic_Gantry_Crane01_"
COUNTS = Counter({PREFIX + "01": 2, PREFIX + "02": 2,
                  PREFIX + "03": 2, PREFIX + "04": 1})
# The surveyed non-Boatyard sites. Other groups may overlap unrelated geometry.
SITES = ((6167.05, 5969.96), (4308.68, 7393.98), (6268.06, 6159.71))


def _rigid(transform):
    if len(transform) != 6 or not all(math.isfinite(v) for v in transform):
        return False
    a, b, c, d = transform[:4]
    return (abs(math.hypot(a, b)-1) < .02 and
            abs(math.hypot(c, d)-1) < .02 and abs(a*c+b*d) < .02)


def _placement(part, anchor):
    a, b, _, _, e, s = part["transform"]
    x, y, _, _, east, south = anchor["transform"]
    distance = math.hypot(e-east, s-south)
    if abs(a*x+b*y) < .98:
        return False
    if part["name"].endswith(("01", "04")):
        return distance < 1
    return 12 < distance < 19


def matches(slug, parts):
    if slug != "erangel" or Counter(p.get("name") for p in parts) != COUNTS:
        return False
    if not all(_rigid(p.get("transform", ())) for p in parts):
        return False
    anchor = next(p for p in parts if p["name"] == PREFIX + "04")
    e, s = anchor["transform"][4:]
    if not any(math.hypot(e-x, s-z) < 1 for x, z in SITES):
        return False
    return all(_placement(p, anchor) for p in parts)


def _side(mesh, bounds):
    x0, z0, y0, x1, z1, y1 = bounds
    x = (x0+x1)/2
    # The 22.9 m source cut shows the continuous side rail.
    for z in (z0+1.3, z1-1.3):
        mesh.beam((x, y0, z), (x, 22.9, z*.72), .65)
    for y in (22.9, y1-.5):
        mesh.beam((x, y, z0+1), (x, y, z1-1), .65)
    for z in np.linspace(z0+1, z1-1, 7):
        mesh.beam((x, 22.9, z), (x, y1-.5, z), .3)


def _end(mesh, bounds):
    x0, z0, y0, x1, z1, y1 = bounds
    z = (z0+z1)/2
    # Each end placement spans the two long rails.
    for x in (x0+.5, x1-.5):
        mesh.beam((x, y0, z), (x, y1, z), .65)
        mesh.beam((x, y1, z), (x, 22.9, z), .5)
    mesh.beam((x0+.5, y1-.3, z), (x1-.5, y1-.3, z), .7)
    mesh.beam((x0-1.5, 22.9, z), (x1+1.5, 22.9, z), .5)


def _machinery(mesh, bounds):
    x0, z0, y0, x1, z1, y1 = bounds
    # A compact open frame avoids inventing walls over the rail opening.
    z = (z0+z1)/2
    for x in (x0+.4, x1-.4):
        mesh.beam((x, y0+.3, z), (x, y1-.3, z), .4)
    mesh.beam((x0+.4, y1-.3, z), (x1-.4, y1-.3, z), .45)


def _crossbeam(mesh, bounds):
    _, z0, _, _, z1, y1 = bounds
    # The high span ties the two side rails across the central machinery.
    for z in (z0+.5, z1-.5):
        mesh.beam((-7.9, y1-.5, z), (7.9, y1-.5, z), .7)


def build(parts):
    layers = {}
    for part in parts:
        mesh = Mesh(part)
        kind = part["name"][-2:]
        {"01": _side, "02": _end, "03": _machinery,
         "04": _crossbeam}[kind](mesh, part["local_bounds_m"])
        for name in mesh.layers:
            layers.setdefault(name, []).append(mesh.faces(name))
    return {name: np.concatenate(values).astype("<f4") for name, values in layers.items()}

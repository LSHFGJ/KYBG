"""Open-frame approximation for isolated Vikendi crane placements."""
import math

import numpy as np
from forms import Mesh

NAME = "SM_VK_Crane_01"
MAPS = {"rondo", "vikendi"}
BOUNDS = np.array([-2.1, -3.2, .02, 2.94, 15.48, 9.14])
TOLERANCE = .03
FOOT_EMBED = .06
MAX_FOOT_DEPTH = 1.5
FEET = ((-.45, 1.0), (-.45, 2.8), (.65, 1.0), (.65, 2.8))


def _rigid(transform):
    if len(transform) != 6 or not all(math.isfinite(v) for v in transform):
        return False
    a, b, c, d = transform[:4]
    return (abs(math.hypot(a, b)-1) < TOLERANCE and
            abs(math.hypot(c, d)-1) < TOLERANCE and
            abs(a*c+b*d) < TOLERANCE and a*d-b*c > 0)


def matches(slug, parts):
    return (slug in MAPS and len(parts) == 1 and
            parts[0].get("name") == NAME and
            _rigid(parts[0].get("transform", ())))


def _valid(part):
    try:
        bounds = np.asarray(part['local_bounds_m'], dtype=float)
        vertical = np.asarray(part['vertical_bounds_m'], dtype=float)
        origin = float(part['origin_height_m'])
        return (bounds.shape == (6,) and vertical.shape == (2,) and
                np.isfinite(bounds).all() and np.isfinite(vertical).all() and
                math.isfinite(origin) and np.allclose(bounds, BOUNDS, atol=.01) and
                np.allclose(vertical, origin + BOUNDS[[2, 5]], atol=.03))
    except (KeyError, TypeError, ValueError):
        return False


def _mast(mesh, bottoms):
    # Section cuts cluster around local z=1.3..3.1 and x=-0.7..1.7.
    for (x, z), bottom in zip(FEET, bottoms):
        mesh.beam((x, bottom, z), (x, 8.9, z), .18)
    for x in (-.45, .65):
        mesh.beam((x, 3.2, 1.0), (x, 7.8, 2.8), .12)
    for y in (3.2, 7.8):
        for z in (1.0, 2.8):
            mesh.beam((-.45, y, z), (.65, y, z), .14)

    for y in (7.5, 8.7):
        mesh.beam((-.45, y, 2.5), (.65, y, 2.5), .14)
        for x in (-.45, .65):
            mesh.beam((x, y, 2.5), (x, y, 2.8), .14)


def _jib(mesh):
    # Long, narrow extent seen in roof outlines and both source sections.
    for x in (-.35, .35):
        mesh.beam((x, 8.7, 2.5), (x, 3.4, 15.1), .16)
        mesh.beam((x, 7.5, 2.5), (x, 2.5, 15.1), .16)
        for i in range(6):
            t, u = i/6, (i+1)/6
            mesh.beam((x, 7.5-5*t, 2.5+12.6*t),
                      (x, 8.7-5.3*u, 2.5+12.6*u), .1)
    for t in (0, .5, 1):
        mesh.beam((-.35, 8.7-5.3*t, 2.5+12.6*t),
                  (.35, 8.7-5.3*t, 2.5+12.6*t), .1)


def _feet(part, field):
    if field is None:
        return [.2] * len(FEET)
    a, b, c, d, east, south = part["transform"]
    origin = part["origin_height_m"]
    bottoms = []
    for x, z in FEET:
        ground = float(field.sample(east+a*x+c*z, south+b*x+d*z))
        if not math.isfinite(ground) or ground < origin-MAX_FOOT_DEPTH:
            return None
        bottoms.append(min(.2, ground-origin-FOOT_EMBED))
    return bottoms


def build(parts, old, field):
    del old
    if not matches("rondo", parts) or not _valid(parts[0]):
        return None
    bottoms = _feet(parts[0], field)
    if bottoms is None:
        return None
    mesh = Mesh(parts[0])
    _mast(mesh, bottoms)
    _jib(mesh)
    return {name: mesh.faces(name) for name in mesh.layers}

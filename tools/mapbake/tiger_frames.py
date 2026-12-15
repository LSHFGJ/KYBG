"""Open proxy for isolated Taego Crane_02 components."""
import math

from forms import Mesh

NAME = 'SM_Tiger_Crane_02'
BOUNDS = (-1.88, -3.31, 1.31, 2.94, 15.37, 9.13)
BEAM_WIDTH = .16


def matches(slug, parts):
    if slug != 'taego' or len(parts) != 1 or parts[0].get('name') != NAME:
        return False
    t = parts[0].get('transform', ())
    if len(t) != 6 or not all(isinstance(v, (int, float)) and math.isfinite(v) for v in t):
        return False
    a, b, c, d = t[:4]
    return (abs(math.hypot(a, b)-1) < .01 and
            abs(math.hypot(c, d)-1) < .01 and
            abs(a*c+b*d) < .01 and a*d-b*c > .98)


def _truss(mesh):
    # Source roof facets run from local z=2.83 to 13.98 and taper downward.
    for x in (-.4, .1):
        mesh.beam((x, 6.7, 2.9), (x, 4.7, 14.8), BEAM_WIDTH)
        mesh.beam((x, 8.8, 2.9), (x, 5.8, 14.8), BEAM_WIDTH)
        for i in range(5):
            t, u = i/5, (i+1)/5
            mesh.beam((x, 6.7-2*t, 2.9+11.9*t),
                      (x, 8.8-3*u, 2.9+11.9*u), BEAM_WIDTH)
    for z, y in ((2.9, 8.8), (8.85, 7.3), (14.8, 5.8)):
        mesh.beam((-.4, y, z), (.1, y, z), BEAM_WIDTH)


def _support(mesh, feet):
    # Keep the base open; the source section includes narrow members here.
    for x in (-.5, .2):
        for z in (-1., 2.9):
            mesh.beam((x, feet[x, z], z), (x, 6.7, z), BEAM_WIDTH)
        mesh.beam((x, 1.45, -1.), (x, 6.7, 2.9), BEAM_WIDTH)
        mesh.beam((x, 6.7, -1.), (x, 6.7, 2.9), BEAM_WIDTH)
    for z in (-1., 2.9):
        mesh.beam((-.5, 6.7, z), (.2, 6.7, z), BEAM_WIDTH)


def _feet(part, field):
    if field is None:
        return None
    a, b, c, d, east, south = part['transform']
    origin = part['origin_height_m']
    feet = {}
    for x in (-.5, .2):
        for z in (-1., 2.9):
            ground = field.sample(east+a*x+c*z, south+b*x+d*z, raw=False)
            if not math.isfinite(ground) or abs(ground-origin) > 1.0:
                return None
            feet[x, z] = ground-origin-.03
    return feet


def build(parts, old, field):
    del old
    if not matches('taego', parts):
        return None
    part = parts[0]
    bounds = part.get('local_bounds_m', ())
    origin = part.get('origin_height_m')
    if (len(bounds) != 6 or not all(math.isfinite(v) for v in bounds) or
            any(abs(a-b) > .03 for a, b in zip(bounds, BOUNDS)) or
            not isinstance(origin, (int, float)) or not math.isfinite(origin)):
        return None
    feet = _feet(part, field)
    if feet is None:
        return None
    mesh = Mesh(part)
    _support(mesh, feet)
    _truss(mesh)
    return {'wall_0': mesh.faces('wall_0')}

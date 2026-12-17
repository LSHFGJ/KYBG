"""Open the surveyed Taego 22_16 bridge while leaving its separate piers intact."""
import numpy as np
from deck_joints import footprint, transverse
from forms import Mesh

END = 'SM_Tiger_Bridge_Small_01'
SPAN = 'SM_Tiger_Bridge_Small_02'
BOUNDS = {END: [-14.52, -4.61, -4.04, .01, 4.61, 1.46],
          SPAN: [0., -4.65, -2.01, 19.86, 4.6, 1.31]}
FRAMES = [(END, (1., 0., 0., 1., 5708.99, 4241.19)),
          (END, (-1., 0., 0., -1., 5786.99, 4241.19)),
          *[(SPAN, (1., 0., 0., 1., x, 4241.19))
            for x in (5708.99, 5728.49, 5747.99, 5767.49)]]

ROTATED_ORIGIN = (1673.97, 3751.67)
ROTATED_AXIS = (-.8136, .5814)
ROTATED_SIDE = (-.5814, -.8136)
ROTATED_FRAMES = [
    (END, (1.057, -.7553, .5814, .8136, 1531.17, 3853.7)),
    (END, (*ROTATED_AXIS, *ROTATED_SIDE, *ROTATED_ORIGIN)),
    *[(SPAN, (*ROTATED_AXIS, *ROTATED_SIDE, x, z)) for x, z in (
        (1673.97, 3751.67), (1658.09, 3763.02), (1642.23, 3774.35),
        (1626.36, 3785.69), (1610.49, 3797.02), (1594.63, 3808.36),
        (1578.76, 3819.7), (1562.9, 3831.03), (1547.03, 3842.37))]]
ROTATED_HEIGHT = 8.6
ROAD_HEIGHT = 8.50
WEST_ROAD_HEIGHT = 8.40
ROTATED_STATIONS = (-14.52, *(19.5*i for i in range(10)), 194.37)

HEIGHT = 5.49
WIDTH = 4.15
DEPTH = .30
STATIONS = (5694.48, 5708.99, 5728.49, 5747.99, 5767.49, 5786.99, 5801.50)


def _matches_frames(parts, frames):
    if len(parts) != len(frames):
        return False
    try:
        remaining = list(frames)
        for part in parts:
            transform = np.asarray(part['transform'], dtype=float)
            if transform.shape != (6,) or not np.isfinite(transform).all():
                return False
            index = next((i for i, (name, frame) in enumerate(remaining)
                          if part['name'] == name and
                          np.allclose(transform, frame, atol=.025, rtol=0)), None)
            if index is None:
                return False
            remaining.pop(index)
        return not remaining
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    return (slug == 'taego' and bool(parts) and
            any(_matches_frames(parts, frames) for frames in (FRAMES, ROTATED_FRAMES)))


def _banks(field):
    banks = []
    for x in (STATIONS[0], STATIONS[-1]):
        values = [float(field.sample(x, z)) for z in (4237.7, 4241.19, 4244.7)]
        if not np.isfinite(values).all() or max(abs(v-HEIGHT) for v in values) > .3:
            return None
        banks.append(values)
    for x in np.linspace(STATIONS[1], STATIONS[-2], 41):
        for z in (4237.7, 4241.19, 4244.7):
            ground = float(field.sample(x, z))
            if not np.isfinite(ground) or ground > HEIGHT + .1:
                return None
    return banks


def _deck(mesh, banks):
    widths = (-WIDTH, 0., WIDTH)
    for i, (left, right) in enumerate(zip(widths, widths[1:])):
        lows = [banks[0][i], *([HEIGHT] * 5), banks[1][i]]
        highs = [banks[0][i+1], *([HEIGHT] * 5), banks[1][i+1]]
        for j, (x, X) in enumerate(zip(STATIONS, STATIONS[1:])):
            mesh.panel([(x, lows[j]-DEPTH, left), (X, lows[j+1]-DEPTH, left),
                        (X, highs[j+1]-DEPTH, right), (x, highs[j]-DEPTH, right)],
                       DEPTH, role='deck')


def _structure(mesh):
    # The authored independent piers top out at 3.49 m, at the span's
    # 3.48 m lower bound. Crossbeams meet them without replacing the piers.
    for x in STATIONS[2:5]:
        mesh.box((x-1.0, 3.48, -3.88), (x+1.0, HEIGHT-DEPTH, 3.88))
    for z in (-4.61, 4.15):
        mesh.box((STATIONS[1], HEIGHT-DEPTH, z),
                 (STATIONS[-2], 6.80, z+.46))
        for a, b in ((STATIONS[0], STATIONS[1]), (STATIONS[-2], STATIONS[-1])):
            mesh.box((a, 1.45, z), (b, 6.95, z+.46))


def build(parts, old, field, *, existing=None):
    if not old or field is None or not matches('taego', parts):
        return None
    try:
        if _matches_frames(parts, ROTATED_FRAMES):
            return _rotated_build(parts, field, existing)
        if any(abs(float(p['origin_height_m'])-HEIGHT) > .03 or
               not np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.03, rtol=0)
               for p in parts):
            return None
        banks = _banks(field)
        if banks is None:
            return None
        mesh = Mesh({'transform': [1., 0., 0., 1., 0., 4241.19], 'origin_height_m': 0.})
        _deck(mesh, banks)
        _structure(mesh)
        return {name: mesh.faces(name) for name in mesh.layers}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _rotated_banks(mesh, field):
    banks = []
    for station in (ROTATED_STATIONS[0], ROTATED_STATIONS[-1]):
        points = mesh.world([(station, 0, z) for z in (-3.5, 0., 3.5)])
        values = [float(field.sample(x, z)) for x, _, z in points]
        if not np.isfinite(values).all() or max(abs(v-ROTATED_HEIGHT) for v in values) > .5:
            return None
        banks.append(values)
    for station in np.linspace(0., 175.5, 91):
        for x, _, z in mesh.world([(station, 0, offset) for offset in (-3.5, 0., 3.5)]):
            ground = float(field.sample(x, z))
            if not np.isfinite(ground) or ground > ROTATED_HEIGHT + .1:
                return None
    return banks


def _junction(mesh, banks, cuts, *, start, end, height):
    left, right = banks
    offsets = [-WIDTH, 0., WIDTH]
    for first, second in zip(cuts, cuts[1:]):
        z, a, b = first
        w, c, d = second
        h, k = np.interp([z, w], offsets, left)
        u, v = np.interp([z, w], offsets, right)
        mesh.panel([(start, h-DEPTH, z), (a, height-DEPTH, z),
                    (c, height-DEPTH, w), (start, k-DEPTH, w)], DEPTH, role='deck')
        mesh.panel([(b, height-DEPTH, z), (end, u-DEPTH, z),
                    (end, v-DEPTH, w), (d, height-DEPTH, w)], DEPTH, role='deck')


def _rotated_deck(mesh, banks, cuts):
    east, west = cuts
    level = [ROTATED_HEIGHT]*3
    _junction(mesh, (banks[0], level), east, start=-14.52, end=19.5, height=ROAD_HEIGHT)
    _junction(mesh, (level, banks[1]), west, start=156., end=194.37, height=WEST_ROAD_HEIGHT)
    start = 2 if east else 0
    stop = len(ROTATED_STATIONS) - (3 if west else 1)
    for i, (left, right) in enumerate(zip((-WIDTH, 0.), (0., WIDTH))):
        low = [banks[0][i], *([ROTATED_HEIGHT] * 10), banks[1][i]]
        high = [banks[0][i+1], *([ROTATED_HEIGHT] * 10), banks[1][i+1]]
        for j in range(start, stop):
            a, b = ROTATED_STATIONS[j:j+2]
            mesh.panel([(a, low[j]-DEPTH, left), (b, low[j+1]-DEPTH, left),
                        (b, high[j+1]-DEPTH, right), (a, high[j]-DEPTH, right)],
                       DEPTH, role='deck')


def _opening(cuts, fallback):
    if not cuts:
        return fallback, fallback
    return min(x for _, x, _ in cuts)-.1, max(x for _, _, x in cuts)+.1


def _rotated_structure(mesh, cuts):
    # Keep the full width of both skew streets clear between the abutments.
    left, start = _opening(cuts[0], 0.)
    end, right = _opening(cuts[1], 175.5)
    for x in (19.5*i for i in range(8)):
        mesh.box((x-1., 6.59, -3.88), (x+1., ROTATED_HEIGHT-DEPTH, 3.88))
    for z in (-4.61, 4.15):
        mesh.box((start, ROTATED_HEIGHT-DEPTH, z), (end, 9.91, z+.46))
        for a, b in ((-14.52, left), (right, 194.37)):
            mesh.box((a, 4.56, z), (b, 10.06, z+.46))


def _rotated_build(parts, field, existing):
    if any(abs(float(p['origin_height_m'])-ROTATED_HEIGHT) > .03 or
           not np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.03, rtol=0)
           for p in parts):
        return None
    mesh = Mesh({'transform': [*ROTATED_AXIS, *ROTATED_SIDE, *ROTATED_ORIGIN],
                 'origin_height_m': 0.})
    banks = _rotated_banks(mesh, field)
    if banks is None:
        return None
    road = footprint(existing, ROAD_HEIGHT, mesh=mesh)
    west = footprint(existing, WEST_ROAD_HEIGHT, mesh=mesh)
    cuts = transverse(road, WIDTH), transverse(west, WIDTH, offset=167.)
    _rotated_deck(mesh, banks, cuts)
    _rotated_structure(mesh, cuts)
    return {name: mesh.faces(name) for name in mesh.layers}

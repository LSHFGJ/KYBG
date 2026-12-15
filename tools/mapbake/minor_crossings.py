"""Open the surveyed Taego 22_16 bridge while leaving its separate piers intact."""
import numpy as np
from forms import Mesh

END = 'SM_Tiger_Bridge_Small_01'
SPAN = 'SM_Tiger_Bridge_Small_02'
BOUNDS = {END: [-14.52, -4.61, -4.04, .01, 4.61, 1.46],
          SPAN: [0., -4.65, -2.01, 19.86, 4.6, 1.31]}
FRAMES = [(END, (1., 0., 0., 1., 5708.99, 4241.19)),
          (END, (-1., 0., 0., -1., 5786.99, 4241.19)),
          *[(SPAN, (1., 0., 0., 1., x, 4241.19))
            for x in (5708.99, 5728.49, 5747.99, 5767.49)]]
HEIGHT = 5.49
WIDTH = 4.15
DEPTH = .30
STATIONS = (5694.48, 5708.99, 5728.49, 5747.99, 5767.49, 5786.99, 5801.50)


def matches(slug, parts):
    if slug != 'taego' or len(parts) != len(FRAMES):
        return False
    try:
        remaining = list(FRAMES)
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


def build(parts, old, field):
    if not old or field is None or not matches('taego', parts):
        return None
    try:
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

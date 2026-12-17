"""Replace the surveyed Taego medium bridge's fused mass with open spans."""
import numpy as np

from forms import Mesh

END = 'SM_Tiger_Bridge_Medium_01'
SPAN = 'SM_Tiger_Bridge_Medium_03'
SIDE = 'SM_Tiger_Bridge_Medium_02_Side'
BOUNDS = {END: [-15.47, -8.65, -3.24, 0., 8.65, 1.41],
          SPAN: [0., -8.65, -2., 19.85, 8.65, .37],
          SIDE: [.02, -.25, 0., 19.53, .25, .92]}
AXIS = (.9507, -.3102, .3102, .9507)
ORIGIN = (6088.73, 3300.42)
HEIGHT = 5.74
THICKNESS = .30
JOINT_OVERLAP = .04
EDGE_WIDTH = .82
PIER_TOP = 3.37
FRAMES = [(END, 6088.73, 3300.42, 1), (END, 6199.96, 3264.13, -1),
          *[(SPAN, x, z, 1) for x, z in (
              (6088.73, 3300.42), (6107.26, 3294.37), (6125.81, 3288.32),
              (6144.34, 3282.27), (6162.88, 3276.23), (6181.42, 3270.18))],
          *[(SIDE, x, z, 1) for x, z in (
              (6091.31, 3308.4), (6086.1, 3292.43), (6109.85, 3302.35),
              (6104.64, 3286.38), (6128.4, 3296.31), (6123.18, 3280.34),
              (6141.72, 3274.29), (6146.93, 3290.26), (6165.47, 3284.21),
              (6160.26, 3268.24), (6184., 3278.16), (6178.79, 3262.19))]]


def matches(slug, parts):
    if slug != 'taego' or len(parts) != len(FRAMES):
        return False
    try:
        remaining = list(FRAMES)
        for part in parts:
            t = np.asarray(part['transform'], dtype=float)
            if t.shape != (6,) or not np.isfinite(t).all():
                return False
            found = next((i for i, (name, x, z, sign) in enumerate(remaining)
                          if part['name'] == name and np.allclose(
                              t, [*(sign * np.asarray(AXIS)), x, z], atol=.025, rtol=0)), None)
            if found is None:
                return False
            remaining.pop(found)
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _valid_parts(parts):
    return all(np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.03, rtol=0)
               and abs(float(p['origin_height_m']) - (HEIGHT if p['name'] == SIDE else 5.37)) < .03
               for p in parts)


def _bank(mesh, field, station):
    points = mesh.world([(station, 0., offset) for offset in (-7., 0., 7.)])
    heights = [float(field.sample(x, z)) for x, _, z in points]
    raw = [float(field.sample(x, z, raw=True)) for x, _, z in points]
    if not np.isfinite(heights).all() or max(abs(h-HEIGHT) for h in heights) > .55:
        return None
    if not np.isfinite(raw).all() or max(abs(a-b) for a, b in zip(raw, heights)) > .15:
        return None
    return heights


def _middle_valid(mesh, field):
    for station in (10., 30., 50., 70., 90., 110.):
        for x, _, z in mesh.world([(station, 0., offset) for offset in (-6., 0., 6.)]):
            raw, ground = float(field.sample(x, z, raw=True)), float(field.sample(x, z))
            if not np.isfinite([raw, ground]).all() or abs(raw-HEIGHT) > .45 or ground > HEIGHT:
                return False
    return True


def _survey(mesh, field):
    banks = [_bank(mesh, field, station) for station in (-20., 137.)]
    if any(bank is None for bank in banks) or not _middle_valid(mesh, field):
        return None
    return banks


def _deck(mesh, banks):
    for i, (a, b) in enumerate(((-7.83, 0.), (0., 7.83))):
        stations = (-20., 0., 117., 137.)
        left = (banks[0][i], HEIGHT, HEIGHT, banks[1][i])
        right = (banks[0][i+1], HEIGHT, HEIGHT, banks[1][i+1])
        for j, (x, X) in enumerate(zip(stations, stations[1:])):
            mesh.panel([(x, left[j]-THICKNESS, a), (X, left[j+1]-THICKNESS, a),
                        (X, right[j+1]-THICKNESS, b), (x, right[j]-THICKNESS, b)],
                       THICKNESS, role='deck')


def _edges(mesh, parts):
    # Small overlaps join the strips to independently baked piers and sides.
    for z in (-8.65, 7.83):
        mesh.box((-JOINT_OVERLAP, PIER_TOP-JOINT_OVERLAP, z-JOINT_OVERLAP),
                 (117.+JOINT_OVERLAP, HEIGHT+JOINT_OVERLAP, z+EDGE_WIDTH+JOINT_OVERLAP))
        mesh.box((-15.47, HEIGHT, z), (0., 6.78, z+EDGE_WIDTH))
        mesh.box((117., HEIGHT, z), (132.47, 6.78, z+EDGE_WIDTH))
    for part in parts:
        if part['name'] != SIDE:
            continue
        side = Mesh(part)
        side.box((.02, 0., -.25), (19.53, .92, .25))
        mesh.layers['wall_0'].append(side.faces('wall_0'))


def build(parts, old, field):
    if not old or field is None or not matches('taego', parts):
        return None
    try:
        if not _valid_parts(parts):
            return None
        mesh = Mesh({'transform': [*AXIS, *ORIGIN], 'origin_height_m': 0.})
        banks = _survey(mesh, field)
        if banks is None:
            return None
        _deck(mesh, banks)
        _edges(mesh, parts)
        return {name: mesh.faces(name) for name in mesh.layers}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

"""Open the surveyed east-west Rondo bridge and retain its roadside props."""
import numpy as np

from forms import Mesh

OLD = 'SM_RO_HS_Old_Bridge_M_01'
END = 'SM_RO_Town_Bridge_L_04'
SIDEWALK = 'SM_NE_OldTown_Sidewalk_01'
PARASOL = 'SM_NE_Parasol'
BODY_BOUNDS = (-12.84, -3.92, -5.17, 12.84, 3.92, 5.17)
END_BOUNDS = (-36.15, -5.41, -10.01, .31, 5.41, .48)
WALK_BOUNDS = (0., -3., -4., 3., .04, .02)
PARASOL_BOUNDS = (-1.36, -1.36, -.96, 1.36, 1.36, 2.49)
EXPECTED = (
    (OLD, (.996, .087, -.087, .996, 6560.75, 3529.43), 1.25, BODY_BOUNDS),
    (END, (.647, .057, .058, -.667, 6548.45, 3528.37), 1.99, END_BOUNDS),
    (END, (-.647, -.057, -.058, .667, 6573.06, 3530.52), 1.99, END_BOUNDS),
    (SIDEWALK, (-.766, .643, -.643, -.766, 6529.23, 3533.27), 2.2, WALK_BOUNDS),
    (SIDEWALK, (-.766, .643, -.643, -.766, 6533.83, 3529.42), 2.2, WALK_BOUNDS),
    (SIDEWALK, (-.766, .643, -.643, -.766, 6531.52, 3531.34), 2.2, WALK_BOUNDS),
    (PARASOL, (-.74, -.882, .882, -.74, 6529.32, 3535.44), 2.15, PARASOL_BOUNDS),
    (PARASOL, (-.74, -.882, .882, -.74, 6533.51, 3531.92), 2.15, PARASOL_BOUNDS),
)
ORIGIN = np.array([6560.75, 3529.43])
AXIS = np.array([.996, .087])
AXIS /= np.linalg.norm(AXIS)
SIDE = np.array([AXIS[1], -AXIS[0]])
WIDTH = 3.5
OFFSETS = (-WIDTH, -WIDTH/2, 0., WIDTH/2, WIDTH)
DEPTH = .3
DECK = 2.47
STATIONS = np.arange(-40., 40.01, .5)


def _ordered(parts):
    if len(parts) != len(EXPECTED):
        return None
    remaining = list(parts)
    ordered = []
    for name, frame, _, _ in EXPECTED:
        found = [p for p in remaining if p['name'] == name and
                 np.asarray(p['transform']).shape == (6,) and
                 np.allclose(p['transform'], frame, atol=.025, rtol=0)]
        if len(found) != 1:
            return None
        ordered.append(found[0])
        remaining.remove(found[0])
    return ordered


def matches(slug, parts):
    if slug != 'rondo' or not parts:
        return False
    try:
        return _ordered(parts) is not None
    except (KeyError, TypeError, ValueError):
        return False


def _valid_parts(parts):
    ordered = _ordered(parts)
    return ordered is not None and all(
        abs(float(p['origin_height_m']) - height) < .03 and
        np.allclose(p['local_bounds_m'], bounds, atol=.03, rtol=0)
        for p, (_, _, height, bounds) in zip(ordered, EXPECTED))


def _ground(field):
    result = []
    for station in STATIONS:
        values = [float(field.sample(*(ORIGIN + station*AXIS + offset*SIDE)))
                  for offset in OFFSETS]
        if not np.isfinite(values).all() or min(values) < 1. or max(values) > 3.5:
            return None
        result.append(values)
    return np.asarray(result)


def _levels(field):
    values = _ground(field)
    if values is None:
        return None
    raw = [float(field.sample(*(ORIGIN + d*AXIS), raw=True)) for d in (-16., 16.)]
    if not np.isfinite(raw).all() or max(abs(x-DECK) for x in raw) > .2:
        return None
    levels = np.maximum(values + .05, DECK)
    for index, station in enumerate(STATIONS):
        if station < -36.:
            ramp = values[0] + (DECK-values[0]) * ((station+40.)/4.)
            levels[index] = np.maximum(values[index], ramp)
        elif station > 38.:
            ramp = levels[-5] + (values[-1]-levels[-5]) * ((station-38.)/2.)
            levels[index] = np.maximum(values[index], ramp)
    levels[0] = values[0]
    levels[-1] = values[-1]
    if np.max(np.abs(np.diff(levels, axis=0))) > .5:
        return None
    return levels


def _deck(mesh, levels):
    for i, (left, right) in enumerate(zip(OFFSETS, OFFSETS[1:])):
        for j, (a, b) in enumerate(zip(STATIONS, STATIONS[1:])):
            top = [(left, levels[j, i], a), (left, levels[j+1, i], b),
                   (right, levels[j+1, i+1], b), (right, levels[j, i+1], a)]
            bottom = [(x, y-DEPTH, z) for x, y, z in top]
            _quad(mesh, top)
            _quad(mesh, bottom[::-1])
            if i == 0:
                _quad(mesh, [bottom[0], bottom[1], top[1], top[0]])
            if i == len(OFFSETS)-2:
                _quad(mesh, [bottom[2], bottom[3], top[3], top[2]])
            if j == 0:
                _quad(mesh, [bottom[3], bottom[0], top[0], top[3]])
            if j == len(STATIONS)-2:
                _quad(mesh, [bottom[1], bottom[2], top[2], top[1]])


def _quad(mesh, points):
    mesh.triangle([points[0], points[1], points[2]], role='deck')
    mesh.triangle([points[0], points[2], points[3]], role='deck')


def _props(parts):
    layers = {}
    for part in parts:
        mesh = Mesh(part)
        if part['name'] == SIDEWALK:
            mesh.box((0., -.08, -3.), (3., .02, 0.))
        else:
            mesh.beam((0., -.95, 0.), (0., 2.3, 0.), .06)
            rim = [(1.36*np.cos(a), 1.8, 1.36*np.sin(a))
                   for a in np.arange(8)*np.pi/4]
            for i in range(8):
                mesh.triangle([(0., 2.49, 0.), rim[(i+1) % 8], rim[i]], role='roof')
        for name in mesh.layers:
            layers.setdefault(name, []).append(mesh.faces(name))
    return {name: np.concatenate(faces).astype('<f4') for name, faces in layers.items()}


def build(parts, old, field):
    if not old or field is None or not matches('rondo', parts):
        return None
    try:
        if not _valid_parts(parts):
            return None
        levels = _levels(field)
        if levels is None:
            return None
        mesh = Mesh({'transform': [*SIDE, *AXIS, *ORIGIN], 'origin_height_m': 0.})
        _deck(mesh, levels)
        result = _props([p for p in parts if p['name'] in (SIDEWALK, PARASOL)])
        result['deck_0'] = mesh.faces('deck_0')
        return result
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

"""Restore one surveyed Rondo bridge as an open span with separate supports."""
from collections import Counter, defaultdict

import numpy as np

from forms import Mesh

SPAN = 'SM_NE_L_CSBridge_01'
END = SPAN + 'A'
EDGE = SPAN + 'B'
FLOOR = 'SM_NE_Concrete_Floor_01'
PIER = 'SM_NE_M_Bridge_Pilla'
COUNTS = Counter({SPAN: 8, END: 2, EDGE: 2, FLOOR: 7, PIER: 7})
STATIONS = {
    SPAN: [-240, -200, -160, -120, -80, -40, 0, 40],
    END: [-250, 90], EDGE: [-250, 90],
    FLOOR: [-200, -140, -100, -60, -20, 40, 80],
    PIER: [-200, -140, -100, -60, -20, 40, 80],
}
BOUNDS = {
    SPAN: [-.01, -13.68, -3.01, 40., 13.68, .12],
    END: [-9.99, -13.68, -3.01, 0., 13.68, .12],
    EDGE: [-36.15, -13.68, -10.04, 0., 13.68, .12],
    FLOOR: [-6.68, -4.28, -2.4, 6.69, 4.28, .21],
    PIER: [-2.21, -6.04, -18.26, 2.24, 6.04, -.68],
}
TARGET = (7374.36, 6212.14)
DEPTH = .75
HALF_WIDTH = 13.68
EDGE_WIDTH = .7
BANKS = ((-290, -288, -286, -284), (124, 125, 126, 127, 128, 129, 130, 132))


def _target(parts):
    found = [p for p in parts if p['name'] == SPAN and
             np.linalg.norm(np.asarray(p['transform'][4:]) - TARGET) < .15]
    return found[0] if len(found) == 1 else None


def _station(part, frame):
    ref, axis, side = frame
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return None
    pos = t[4:] - ref[4:]
    if abs(pos @ side) > .6 or abs(np.linalg.det(t[:4].reshape(2, 2))) < .1:
        return None
    value = pos @ axis
    if part['name'] == FLOOR:
        return value
    alignment = t[:2] @ axis
    sign = 1 if alignment > 0 else -1
    if not np.allclose(t[:4], sign * ref[:4], atol=.05, rtol=0):
        return None
    return value - 40 if part['name'] == SPAN and alignment < 0 else value


def _station_match(parts, target, name):
    ref = np.asarray(target['transform'], dtype=float)
    axis = ref[:2] / np.linalg.norm(ref[:2])
    side = np.array([-axis[1], axis[0]])
    frame = (ref, axis, side)
    values = [_station(p, frame) for p in parts if p['name'] == name]
    if any(v is None for v in values):
        return False
    return np.allclose(sorted(values), STATIONS[name], atol=.6, rtol=0)


def matches(slug, parts):
    if slug != 'rondo' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        target = _target(parts)
        if target is None or not np.allclose(target['transform'][:4],
                                              [.862, -.506, .506, .862], atol=.002):
            return False
        return all(_station_match(parts, target, name) for name in STATIONS)
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _parts_valid(parts):
    for part in parts:
        name = part['name']
        expected_height = -13.05 if name == FLOOR else 5.48 if name == PIER else 5.5
        height = part['origin_height_m']
        if not np.isfinite(height) or abs(height - expected_height) > .03:
            return False
        if not np.allclose(part['local_bounds_m'], BOUNDS[name], atol=.03, rtol=0):
            return False
    return True


def _raw(mesh, field, x, *, z):
    east, _, south = mesh.world([(x, 0, z)])[0]
    return field.sample(east, south, raw=True)


def _verified_surface(parts, field):
    for part in parts:
        if part['name'] != SPAN:
            continue
        mesh = Mesh(part)
        for x in (2, 20, 38):
            height = _raw(mesh, field, x, z=0)
            if not np.isfinite(height) or abs(height - 5.62) > .3:
                return False
    return True


def _bank_levels(mesh, field, stations):
    levels = np.array([[_raw(mesh, field, x, z=z) for z in (-10, 0, 10)]
                       for x in stations], dtype=float)
    if not np.isfinite(levels).all() or np.any(np.abs(np.diff(levels, axis=0)) > 3.1):
        return None
    inner = levels[-1] if stations[0] < 0 else levels[0]
    outer = levels[0] if stations[0] < 0 else levels[-1]
    endpoint = stations[0] if stations[0] < 0 else stations[-1]
    ground = [field.sample(e, s) for e, _, s in mesh.world([(endpoint, 0, z) for z in (-10, 0, 10)])]
    if np.any(np.abs(inner - 5.62) > .3) or np.any(np.abs(outer - ground) > .3):
        return None
    levels[-1 if stations[0] < 0 else 0] = 5.62
    return levels - mesh.origin[1]


def _bank(mesh, stations, levels):
    offsets = (-HALF_WIDTH, -10, 0, 10, HALF_WIDTH)
    samples = (0, 0, 1, 2, 2)
    for i, (start, end) in enumerate(zip(stations, stations[1:])):
        for j in range(4):
            near, far = offsets[j:j+2]
            y = levels[i:i+2, [samples[j], samples[j+1]]] - DEPTH
            mesh.panel([(start, y[0, 0], near), (end, y[1, 0], near),
                        (end, y[1, 1], far), (start, y[0, 1], far)],
                       DEPTH, role='deck')


def _carriageway(mesh, banks):
    mesh.box((-284, .12-DEPTH, -HALF_WIDTH),
             (124, .12, HALF_WIDTH), role='deck')
    for z in (-HALF_WIDTH, HALF_WIDTH - EDGE_WIDTH):
        mesh.box((-284, -3.01, z), (124, .12, z + EDGE_WIDTH))
    for stations, levels in zip(BANKS, banks):
        _bank(mesh, stations, levels)


def _support(part, layers):
    mesh = Mesh(part)
    low, top = part['local_bounds_m'][2], part['local_bounds_m'][5]
    if part['name'] == PIER:
        low -= .08
        top += .12
    mesh.footprint(part, top-low, top=top, role='wall')
    triangles = mesh.faces('wall_0')
    cross = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
    layers['wall_0'].append(triangles[np.linalg.norm(cross, axis=1) > 1e-5])


def _build(parts, field):
    if not _parts_valid(parts) or not _verified_surface(parts, field):
        return None
    mesh = Mesh(_target(parts))
    banks = [_bank_levels(mesh, field, stations) for stations in BANKS]
    if any(levels is None for levels in banks):
        return None
    _carriageway(mesh, banks)
    layers = defaultdict(list)
    for name in mesh.layers:
        layers[name].append(mesh.faces(name))
    for part in parts:
        if part['name'] in (PIER, FLOOR):
            _support(part, layers)
    return {name: np.concatenate(faces).astype('<f4') for name, faces in layers.items()}


def build(parts, old, field):
    if not old or field is None or not matches('rondo', parts):
        return None
    try:
        return _build(parts, field)
    except (KeyError, TypeError, ValueError, IndexError):
        return None

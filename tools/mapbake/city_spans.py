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
NARROW_WIDTH = 12.9
MAX_GRADE = .1
WING_TIP_LENGTH = 3.7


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


def _bank_specs(parts, mesh):
    spans = []
    inverse = np.linalg.inv(mesh.basis)
    for part in parts:
        if part['name'] != EDGE:
            continue
        points = Mesh(part).world([(-36.15, 0, 0), (0, 0, 0)])
        local = (points - mesh.origin) @ inverse
        spans.append(sorted(local[:, 0]))
    spans.sort()
    if len(spans) != 2 or not np.allclose(spans, [(-286.15, -250), (90, 126.15)], atol=.3):
        raise ValueError('unexpected wing placement')
    return spans


def _ground(mesh, field, x, *, z):
    east, _, south = mesh.world([(x, 0, z)])[0]
    return field.sample(east, south)


def _bank_levels(mesh, field, span):
    start, end = span
    outer, inner = (start, end) if start < 0 else (end, start)
    offsets = (-NARROW_WIDTH, -10, 0, 10, NARROW_WIDTH)
    ground = np.array([_ground(mesh, field, outer, z=z) for z in offsets])
    top = mesh.origin[1] + .12
    if not np.isfinite(ground).all() or np.any(abs(top - ground) / abs(inner - outer) > MAX_GRADE):
        return None
    middle = (inner + outer) / 2
    terrain = [_ground(mesh, field, middle, z=z) for z in (-10, 0, 10)]
    if not np.isfinite(terrain).all() or np.any(np.array(terrain) > (top + ground[1:4]) / 2 + .2):
        return None
    return ground - mesh.origin[1]


def _ramp_stations(span):
    start, end = span
    if start < 0:
        return (start, start + WING_TIP_LENGTH, end), (NARROW_WIDTH, 13.6, HALF_WIDTH)
    return (start, end - WING_TIP_LENGTH, end), (HALF_WIDTH, 13.6, NARROW_WIDTH)


def _ramp_rows(span, ground):
    stations, widths = _ramp_stations(span)
    outer = span[0] if span[0] < 0 else span[1]
    inner = span[1] if span[0] < 0 else span[0]
    rows = []
    for x, width in zip(stations, widths):
        fraction = (x - outer) / (inner - outer)
        levels = ground + fraction * (.12 - ground) - DEPTH
        rows.append([(x, y, z) for y, z in zip(levels, (-width, -10, 0, 10, width))])
    return rows


def _bank(mesh, span, ground):
    rows = _ramp_rows(span, ground)
    for a, b in zip(rows, rows[1:]):
        for j in range(4):
            mesh.panel([a[j], b[j], b[j+1], a[j+1]], DEPTH, role='deck')


def _carriageway(mesh, spans, banks):
    left, right = spans[0][1], spans[1][0]
    mesh.box((left, .12-DEPTH, -HALF_WIDTH),
             (right, .12, HALF_WIDTH), role='deck')
    for z in (-HALF_WIDTH, HALF_WIDTH - EDGE_WIDTH):
        mesh.box((left, -3.01, z), (right, .12, z + EDGE_WIDTH))
    for span, ground in zip(spans, banks):
        _bank(mesh, span, ground)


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
    spans = _bank_specs(parts, mesh)
    banks = [_bank_levels(mesh, field, span) for span in spans]
    if any(levels is None for levels in banks):
        return None
    _carriageway(mesh, spans, banks)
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

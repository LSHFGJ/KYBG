"""Restore a surveyed scaled construction bridge while preserving floor layers."""
from collections import Counter, defaultdict
from itertools import product

import numpy as np

import city_spans as city
import construction_spans as construction
from forms import Mesh

SPAN, END = construction.SPAN, construction.END
PIER, FLOOR = construction.PIER, construction.FLOOR
BOUNDS = construction.BOUNDS
COUNTS = Counter({SPAN: 4, END: 2, PIER: 3, FLOOR: 3})
SCALE = .875
ROAD = construction.ROAD_TOP
DEPTH = .8


def _frame(parts):
    spans = [p for p in parts if p['name'] == SPAN]
    ref = np.asarray(spans[0]['transform'], dtype=float)
    if ref.shape != (6,) or not np.isfinite(ref).all():
        return None
    axis, side = ref[:2], ref[2:4]
    if abs(np.linalg.norm(axis) - SCALE) > .004:
        return None
    if not np.allclose(side, [-axis[1], axis[0]], atol=.003, rtol=0):
        return None
    origins = [np.asarray(p['transform'][4:], dtype=float) for p in spans]
    anchor = min(origins, key=lambda p: p @ axis)
    return anchor, axis, side


def _basis(name, station, axis, *, side):
    if name == FLOOR:
        return [axis[1] * .807, -axis[0] * .807, axis[0] * .543, axis[1] * .543]
    direction = -axis if name == END and station == 4 else axis
    return [*direction, *side]


def _valid_station(part, frame):
    anchor, axis, side = frame
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return False
    delta = t[4:] - anchor
    x = delta @ axis / (axis @ axis)
    z = delta @ side / (side @ side)
    name = part['name']
    station = round(x / 20)
    expected = range(4) if name == SPAN else (0, 4) if name == END else (1, 2, 3)
    if station not in expected or abs(x - station * 20) > .2 or abs(z) > .2:
        return False
    return np.allclose(t[:4], _basis(name, station, axis, side=side), atol=.004, rtol=0)


def _unique_stations(parts, frame):
    for name in COUNTS:
        stations = [round((np.asarray(p['transform'][4:]) - frame[0]) @ frame[1] /
                          (frame[1] @ frame[1]) / 20) for p in parts if p['name'] == name]
        if len(set(stations)) != len(stations):
            return False
    return True


def matches(slug, parts):
    if slug != 'rondo' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        frame = _frame(parts)
        if frame is None or not all(_valid_station(p, frame) for p in parts):
            return False
        return _unique_stations(parts, frame)
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _height_and_bounds(parts):
    height = next(p['origin_height_m'] for p in parts if p['name'] == SPAN)
    for part in parts:
        expected = height - 18.53 * SCALE if part['name'] == FLOOR else height
        if not np.isfinite(part['origin_height_m']) or abs(part['origin_height_m'] - expected) > .06:
            return False
        if not np.allclose(part['local_bounds_m'], BOUNDS[part['name']], atol=.03, rtol=0):
            return False
    return True


def _sample(mesh, field, x, *, z, raw):
    east, _, south = mesh.world([(x, 0, z)])[0]
    value = field.sample(east, south, raw=raw)
    if not np.isfinite(value):
        raise ValueError('missing terrain evidence')
    return value


def _surface_valid(parts, field):
    for part in parts:
        if part['name'] != SPAN:
            continue
        mesh = Mesh(part)
        for x, z in product(range(2, 20, 2), (-4, 0, 4)):
            if _sample(mesh, field, x, z=z, raw=True) < mesh.origin[1] + 1.0:
                return False
    return True


def _landing(mesh, field, layers):
    road = mesh.origin[1] + ROAD
    # The far abutment is mirrored. Orient both strips with outward normals.
    lateral = -1 if np.linalg.det(mesh.basis) > 0 else 1
    rows = []
    for x in (-20., -18., -16.12, -12., -8., -4., 0.):
        row = []
        for z in (-6.55 * lateral, 0., 6.55 * lateral):
            ground = _sample(mesh, field, x, z=z, raw=False)
            raw = _sample(mesh, field, x, z=z, raw=True)
            level = road if x == 0 else max(ground, raw)
            if abs(level - road) > 1.35:
                raise ValueError('unverified landing')
            row.append(level - mesh.origin[1])
        rows.append((x, row))
    mesh.basis[[0, 2]] = [mesh.basis[2] * lateral, mesh.basis[0]]
    mesh.deck_strip(rows, width=6.55, depth=DEPTH)
    layers['deck_0'].append(mesh.faces('deck_0'))


def _old_valid(parts, old):
    roof = np.asarray(old.get('roof_0', []), dtype=float)
    if roof.shape != (6, 3, 3) or not np.isfinite(roof).all() or 'wall_0' not in old:
        return False
    height = next(p['origin_height_m'] for p in parts if p['name'] == SPAN)
    return roof[:, :, 1].min() < height - 5 and abs(roof[:, :, 1].max() - height - 1.28) < .08


def _assemble(parts, old, field):
    layers = defaultdict(list)
    for part in parts:
        if part['name'] == SPAN:
            construction._deck(part, layers)
        elif part['name'] == END:
            _landing(Mesh(part), field, layers)
        else:
            city._support(part, layers)
    result = {key: np.concatenate(faces).astype('<f4') for key, faces in layers.items()}
    result.update({key: value for key, value in old.items() if key not in ('roof_0', 'wall_0')})
    return result


def build(parts, old, field):
    if not old or field is None or not matches('rondo', parts):
        return None
    try:
        if not _old_valid(parts, old) or not _height_and_bounds(parts) or not _surface_valid(parts, field):
            return None
        return _assemble(parts, old, field)
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, np.linalg.LinAlgError):
        return None

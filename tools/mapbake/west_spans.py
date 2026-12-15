"""Restore the surveyed Rondo western bridge as an open span."""
from collections import Counter, defaultdict

import numpy as np

import city_spans as city
from forms import Mesh
from river_spans import _wood

SPAN, END, EDGE, FLOOR, PIER = city.SPAN, city.END, city.EDGE, city.FLOOR, city.PIER
WOOD = 'SM_DO_CoveredWoodStack'
BOUNDS = {**city.BOUNDS, WOOD: [-1.77, -1.56, -.02, 1.77, 1.56, 2.08]}
# Each tuple is the measured direction, east and south of one source instance.
SITES = {
    SPAN: [(-1, 2258.65, 6502.92), (-1, 2221.06, 6489.31), (-1, 2296.26, 6516.55),
           (1, 2333.87, 6530.18), (1, 2371.46, 6543.79), (-1, 2333.87, 6530.18)],
    END: [(-1, 2174.06, 6472.29), (1, 2418.45, 6560.80)],
    EDGE: [(1, 2174.06, 6472.29), (-1, 2418.45, 6560.80)],
    PIER: [(1, 2183.41, 6475.84), (1, 2220.97, 6489.44), (-1, 2277.56, 6509.62),
           (-1, 2409.10, 6557.26), (-1, 2371.55, 6543.66), (-1, 2315.17, 6523.25)],
    FLOOR: [(1, 2183.41, 6475.90), (1, 2220.97, 6489.50), (-1, 2277.56, 6509.55),
            (-1, 2409.10, 6557.20), (-1, 2371.55, 6543.60), (-1, 2315.17, 6523.18)],
    WOOD: [(1, 2330.20, 6522.39)],
}
BASIS = {FLOOR: [.275, -.759, .511, .185], WOOD: [-.171, .985, -.985, -.171]}
DEFAULT_BASIS = [.94, .341, -.341, .94]
GROUND_OVERLAP = .08
MAX_FOUNDATION_DEPTH = 40.


def _signature(parts, name, sites):
    pending = list(sites)
    for part in (p for p in parts if p['name'] == name):
        transform = np.asarray(part['transform'], dtype=float)
        if transform.shape != (6,) or not np.isfinite(transform).all():
            return False
        basis = np.asarray(BASIS.get(name, DEFAULT_BASIS))
        hit = next((site for site in pending
                    if np.allclose(transform[:4], site[0] * basis, atol=.003, rtol=0)
                    and np.linalg.norm(transform[4:] - site[1:]) < .15), None)
        if hit is None:
            return False
        pending.remove(hit)
    return not pending


def matches(slug, parts):
    if slug != 'rondo' or Counter(p.get('name') for p in parts) != Counter({k: len(v) for k, v in SITES.items()}):
        return False
    try:
        return all(_signature(parts, name, sites) for name, sites in SITES.items())
    except (KeyError, TypeError, ValueError):
        return False


def _span_surface(part, field):
    mesh = Mesh(part)
    for x in (10, 20, 30):
        e, _, s = mesh.world([(x, 0, 0)])[0]
        h = field.sample(e, s, raw=True)
        if not np.isfinite(h) or abs(h - 14.43) > .35:
            return False
    return True


def _part_valid(part, field):
    name = part['name']
    height = {FLOOR: -4.24, PIER: 14.29, WOOD: 14.07}.get(name, 14.31)
    if abs(part['origin_height_m'] - height) > .03 or not np.isfinite(part['origin_height_m']):
        return False
    if not np.allclose(part['local_bounds_m'], BOUNDS[name], atol=.03, rtol=0):
        return False
    return name != SPAN or _span_surface(part, field)


def _valid(parts, field):
    return all(_part_valid(part, field) for part in parts)


def _banks(parts, mesh):
    inverse = np.linalg.inv(mesh.basis)
    spans = []
    for p in parts:
        if p['name'] == EDGE:
            points = Mesh(p).world([(-36.15, 0, 0), (0, 0, 0)])
            spans.append(sorted(((points - mesh.origin) @ inverse)[:, 0]))
    return sorted(spans)


def _foundation(part, field, layers):
    mesh = Mesh(part)
    left, back, bottom, right, front, _ = part['local_bounds_m']
    points = mesh.world([(x, 0, z) for x in np.linspace(left, right, 9)
                         for z in np.linspace(back, front, 7)])
    ground = np.array([field.sample(e, s) for e, _, s in points])
    if not np.isfinite(ground).all():
        raise ValueError('missing foundation terrain')
    floor_bottom = mesh.origin[1] + bottom
    lowest = float(ground.min()) - GROUND_OVERLAP
    if floor_bottom - lowest > MAX_FOUNDATION_DEPTH:
        raise ValueError('unexpected foundation depth')
    if lowest < floor_bottom:
        mesh.footprint(part, floor_bottom - lowest, top=bottom, role='wall')
        triangles = mesh.faces('wall_0')
        cross = np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0])
        triangles = triangles[np.linalg.norm(cross, axis=1) > 1e-5]
        if not len(triangles):
            raise ValueError('empty foundation')
        layers['wall_0'].append(triangles)


def _add_part(part, field, layers):
    if part['name'] in (PIER, FLOOR):
        city._support(part, layers)
        if part['name'] == FLOOR:
            _foundation(part, field, layers)
    elif part['name'] == WOOD:
        for name, triangles in _wood(part, field).items():
            layers[name].append(triangles)


def _anchor(parts):
    return next(p for p in parts if p['name'] == SPAN and p['transform'][0] > 0
                and np.linalg.norm(np.asarray(p['transform'][4:]) - [2333.87, 6530.18]) < .15)


def _build(parts, field):
    if not _valid(parts, field):
        return None
    mesh = Mesh(_anchor(parts))
    spans = _banks(parts, mesh)
    if not np.allclose(spans, [(-206.15, -170), (90, 126.15)], atol=.25, rtol=0):
        return None
    banks = [city._bank_levels(mesh, field, span) for span in spans]
    if any(levels is None for levels in banks):
        return None
    city._carriageway(mesh, spans, banks)
    layers = defaultdict(list)
    for name in mesh.layers:
        layers[name].append(mesh.faces(name))
    for part in parts:
        _add_part(part, field, layers)
    return {name: np.concatenate(triangles).astype('<f4') for name, triangles in layers.items()}


def build(parts, old, field):
    if not old or field is None or not matches('rondo', parts):
        return None
    try:
        return _build(parts, field)
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, np.linalg.LinAlgError):
        return None

"""Restore three surveyed Rondo construction bridges."""
from collections import Counter, defaultdict

import numpy as np

import city_spans as city
import west_spans as west
from forms import Mesh

SPAN = 'SM_NE_M_Bridge_Construction'
END = 'SM_NE_M_Bridge'
PIER, FLOOR = city.PIER, city.FLOOR
BOUNDS = {
    SPAN: [0, -6.74, -2.76, 20.03, 6.74, 1.28],
    END: [-16.12, -6.55, -3.31, .11, 6.55, .15],
    PIER: city.BOUNDS[PIER], FLOOR: city.BOUNDS[FLOOR],
}
SITES = (
    dict(anchor=[6512.49, 5447.70], step=[-19.915, 1.866], count=18,
         basis=[-.996, .093, -.093, -.996], floor=[.075, .803, -.541, .051],
         height=5.52, ends=(0,)),
    dict(anchor=[6903.68, 256.02], step=[19.97, 1.42], count=7,
         basis=[.998, .071, -.071, .998], floor=[.057, -.805, .542, .039],
         height=15.76, ends=(0, 7)),
    dict(anchor=[4599.80, 6361.60], step=[1.645, -19.95], count=4,
         basis=[.082, -.997, .877, .072], floor=[-.804, -.066, .039, -.476],
         height=57.12, ends=(0, 4), graded=True),
)
# The connecting bridge's measured top is +0.15 m; the construction part's
# +1.28 m is its overall bounding height, not an identified road surface.
ROAD_TOP = .15
ROAD_BOTTOM = -.65
JOINT = .08


def _station_index(part, name, site):
    transform = np.asarray(part['transform'], dtype=float)
    if transform.shape != (6,) or not np.isfinite(transform).all():
        return None
    anchor, step = np.array(site['anchor']), np.array(site['step'])
    indices = list(site['ends'] if name == END else range(site['count']))
    distance = [np.linalg.norm(transform[4:] - (anchor + step * i)) for i in indices]
    index = indices[int(np.argmin(distance))]
    direction = np.array(site['floor'] if name == FLOOR else site['basis'])
    if name == END and index:
        direction[:2] *= -1
    if min(distance) > .3 or not np.allclose(transform[:4], direction, atol=.003, rtol=0):
        return None
    return index


def _stations(parts, name, site):
    seen = set()
    for part in (p for p in parts if p['name'] == name):
        index = _station_index(part, name, site)
        if index is None or index in seen:
            return False
        seen.add(index)
    if name == END:
        expected = set(site['ends'])
    elif name == SPAN:
        expected = set(range(site['count']))
    else:
        expected = set(range(1, site['count']))
    return seen == expected


def _site(parts):
    names = Counter(p.get('name') for p in parts)
    for site in SITES:
        count = site['count']
        expected = Counter({SPAN: count, END: len(site['ends']), PIER: count - 1, FLOOR: count - 1})
        if names == expected and all(_stations(parts, name, site) for name in expected):
            return site
    return None


def matches(slug, parts):
    if slug != 'rondo':
        return False
    try:
        return _site(parts) is not None
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _valid_part(part, field, site):
    name = part['name']
    height = site['height'] - 18.53 if name == FLOOR else site['height']
    if not np.isfinite(part['origin_height_m']) or abs(part['origin_height_m'] - height) > .03:
        return False
    if not np.allclose(part['local_bounds_m'], BOUNDS[name], atol=.03, rtol=0):
        return False
    if name != SPAN:
        return True
    mesh = Mesh(part)
    for x in (3, 10, 17):
        east, _, south = mesh.world([(x, 0, 0)])[0]
        surface = field.sample(east, south, raw=True)
        if not np.isfinite(surface) or surface < height + 1.0:
            return False
    return True


def _deck(part, layers):
    mesh = Mesh(part)
    left, back, _, right, front, _ = part['local_bounds_m']
    # The broad source facet occupies -6.71..6.71; do not invent railings.
    if part['name'] == SPAN:
        back, front = -6.71, 6.71
    mesh.box((left - JOINT, ROAD_BOTTOM, back),
             (right + JOINT, ROAD_TOP, front), role='deck')
    layers['deck_0'].append(mesh.faces('deck_0'))


def _approach(part, field, layers):
    mesh = Mesh(part)
    road = mesh.origin[1] + ROAD_TOP
    for x in (-5., -10., -15.):
        east, _, south = mesh.world([(x, 0, 0)])[0]
        surface = field.sample(east, south, raw=True)
        if not np.isfinite(surface) or abs(surface - road) > .35:
            raise ValueError('unverified bridge approach')
    width = part['local_bounds_m'][4]
    offsets = (-width, 0., width)
    ground = []
    for z in offsets:
        east, _, south = mesh.world([(-20., 0, z)])[0]
        level = field.sample(east, south)
        if not np.isfinite(level) or abs(level - road) > .8:
            raise ValueError('unverified bridge landing')
        ground.append(level - mesh.origin[1])
    for i in range(2):
        a, b = offsets[i:i+2]
        mesh.panel([(-20, ground[i] - .8, a), (-16.12, ROAD_BOTTOM, a),
                    (-16.12, ROAD_BOTTOM, b), (-20, ground[i+1] - .8, b)],
                   .8, role='deck')
    layers['deck_0'].append(mesh.faces('deck_0'))


def _opposite_approach(parts, field, site):
    if len(site['ends']) != 1:
        return True
    part = next(p for p in parts if p['name'] == SPAN and
                np.linalg.norm(np.asarray(p['transform'][4:]) - np.asarray(site['anchor'])) < .2)
    mesh = Mesh(part)
    for x in (365., 370.):
        east, _, south = mesh.world([(x, 0, 0)])[0]
        surface = field.sample(east, south, raw=True)
        if not np.isfinite(surface) or abs(surface - (mesh.origin[1] + ROAD_TOP)) > .35:
            return False
    return True


def _graded_row(mesh, field, x):
    width = 6.55
    row = []
    for z in (-width, 0., width):
        sample_z = np.clip(z, -5., 5.) if x not in (-20., 0.) else z
        east, _, south = mesh.world([(x, 0, sample_z)])[0]
        ground = field.sample(east, south)
        raw = field.sample(east, south, raw=True) if x not in (-20., 0.) else ground
        if not np.isfinite(ground) or not np.isfinite(raw):
            raise ValueError('missing approach profile')
        level = mesh.origin[1] + ROAD_TOP if x == 0. else max(ground, raw)
        if abs(level - mesh.origin[1] - ROAD_TOP) > 1.0:
            raise ValueError('unexpected approach elevation')
        row.append((x, level - mesh.origin[1] - .8, z))
    return row


def _graded_approach(part, field, layers):
    mesh = Mesh(part)
    rows = [_graded_row(mesh, field, x) for x in (-20., -15., -10., -5., 0.)]
    for left, right in zip(rows, rows[1:]):
        for i in range(2):
            mesh.panel([left[i], right[i], right[i+1], left[i+1]], .8, role='deck')
    layers['deck_0'].append(mesh.faces('deck_0'))


def _add_part(part, field, context):
    layers, site = context
    name = part['name']
    if name == END and site.get('graded'):
        _graded_approach(part, field, layers)
    elif name in (SPAN, END):
        _deck(part, layers)
        if name == END:
            _approach(part, field, layers)
    else:
        city._support(part, layers)
        if name == FLOOR:
            west._foundation(part, field, layers)


def _build(parts, field, site):
    if not all(_valid_part(part, field, site) for part in parts):
        return None
    if not _opposite_approach(parts, field, site):
        return None
    layers = defaultdict(list)
    for part in parts:
        _add_part(part, field, (layers, site))
    return {name: np.concatenate(faces).astype('<f4') for name, faces in layers.items()}

def build(parts, old, field):
    if not old or field is None or not matches('rondo', parts):
        return None
    try:
        return _build(parts, field, _site(parts))
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, np.linalg.LinAlgError):
        return None

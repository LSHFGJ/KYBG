"""Rebuild the reviewed Karakin harbour group as separate structures."""
from collections import Counter, defaultdict
import math

import numpy as np
from engine.envelopes import build_upper_envelopes
from engine.roofs import build_roofs
from engine.walls import build_buildings
from tiled_pipeline import architecture
from tiled_pipeline.export import indexed

import dock_frames
import desert_caps
from forms import Mesh

SHED = 'SM_Summerland_Shed_01'
SEA = 'Summerland_Town_04_Seawall'
NAMES = Counter({SHED: 2, SEA: 1, dock_frames.BASE: 1, dock_frames.TOP: 1})
ANCHOR = (1553.92, 1284.97)
CRANE_PLACEMENTS = {
    dock_frames.BASE: ([.745, -.088, .088, .745, 1547.17, 1243.56], -8.19),
    dock_frames.TOP: ([-.025, -.649, .649, -.025, 1547.10, 1243.56], -7.62),
}
PIER_HEIGHT = 3.27
BASE_TOP = 17.92


def matches(slug, parts):
    if slug != 'karakin' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    try:
        for part in parts:
            t = np.asarray(part['transform'], dtype=float)
            if t.shape != (6,) or not np.isfinite(t).all():
                return False
            if abs(np.linalg.det(t[:4].reshape(2, 2))) < .3:
                return False
        sea = next(p for p in parts if p['name'] == SEA)
        return math.dist(sea['transform'][4:], ANCHOR) < .1
    except (KeyError, TypeError, ValueError):
        return False


def _append(layers, faces):
    for name, values in faces.items():
        if len(values):
            layers[name].append(values)


def _shed(part, field):
    points = np.concatenate([np.asarray(ring) for ring in part['outlines']])
    low, high = points.min(axis=0) - 2, points.max(axis=0) + 2
    data = {'instances': [part], 'bounds_m': [*low, *high]}
    body = build_buildings(data, terrain_height=field.sample)
    groups, nodes = body['groups'], body['nodes']
    nodes.extend(build_upper_envelopes(groups, nodes))
    nodes.extend(build_roofs(data, groups=groups)['nodes'])
    batches, _ = architecture.batches({'groups': groups, 'nodes': nodes}, field)
    result = {}
    for (role, level), faces in batches.items():
        mesh = indexed(faces)
        if len(mesh['indices']):
            result[f'{role}_{level}'] = mesh['POSITION'][mesh['indices']].reshape(-1, 3, 3)
    return result


def _check_crane(parts):
    for part in parts:
        if part['name'] not in CRANE_PLACEMENTS:
            continue
        transform, height = CRANE_PLACEMENTS[part['name']]
        if (not np.allclose(part['transform'], transform, atol=.005, rtol=0)
                or abs(part['origin_height_m'] - height) > .02):
            raise ValueError('unexpected crane placement')
    sea = next(part for part in parts if part['name'] == SEA)
    if abs(sea['origin_height_m'] - PIER_HEIGHT) > .02:
        raise ValueError('unexpected pier height')


def _base(part, mesh, deck_height):
    _, _, low, _, _, top = part['local_bounds_m']
    deck = deck_height - part['origin_height_m']
    t = (deck - low) / (top - low)
    if not 0 < t < 1:
        raise ValueError('pier does not intersect crane supports')
    for x in (-1, 1):
        for z in (-1, 1):
            start = (x*(2.05-t), deck, z*(5.8-4.75*t))
            mesh.beam(start, (x*1.05, top, z*1.05), .32)
        for y in ((low+top)/2, top-.2):
            ratio = (y-low)/(top-low)
            xx, zz = x*(2.05-ratio), 5.8-4.75*ratio
            mesh.beam((xx, y, -zz), (xx, y, zz), .22)
        mesh.beam((x*1.05, top, -1.05), (x*1.05, top, 1.05), .32)
        mesh.beam((-1.05, top, x*1.05), (1.05, top, x*1.05), .32)
    mesh.beam((-1.05, top, 0), (1.05, top, 0), .32)


def _crane(part, *, deck_height):
    expected = dock_frames.BOUNDS[part['name']]
    if not np.allclose(part['local_bounds_m'], expected, atol=.1):
        raise ValueError('unexpected crane dimensions')
    mesh = Mesh(part)
    if part['name'] == dock_frames.BASE:
        _base(part, mesh, deck_height)
    else:
        dock_frames._dock_top(part, mesh)
        low = part['local_bounds_m'][2]
        for z in (-1.45, 0, 1.45):
            mesh.beam((0, BASE_TOP-part['origin_height_m'], z), (0, low+1, z), .3)
    return {name: mesh.faces(name) for name in mesh.layers}


def _seawall(part):
    if not np.allclose(part['local_bounds_m'], [-24, -64, -4.8, 0, 0, 0], atol=.1):
        raise ValueError('unexpected seawall dimensions')
    mesh = Mesh(part)
    mesh.footprint(part, 4.65, top=-.15, role='wall')
    mesh.footprint(part, .15, top=0, role='deck')
    return {name: mesh.faces(name) for name in mesh.layers}


def build(parts, old, field):
    if not matches('karakin', parts) or not old:
        raise ValueError('unsupported harbour group')
    _check_crane(parts)
    layers = defaultdict(list)
    for part in parts:
        if part['name'] == SHED:
            faces = _shed(part, field)
            faces = desert_caps.build([part], faces, field) or faces
        elif part['name'] == SEA:
            faces = _seawall(part)
        else:
            faces = _crane(part, deck_height=PIER_HEIGHT)
        if not faces:
            raise ValueError('missing component geometry')
        _append(layers, faces)
    return {name: np.concatenate(values).astype('<f4') for name, values in layers.items()}

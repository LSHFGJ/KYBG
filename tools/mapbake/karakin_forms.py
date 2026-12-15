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


def _crane(part):
    expected = dock_frames.BOUNDS[part['name']]
    if not np.allclose(part['local_bounds_m'], expected, atol=.1):
        raise ValueError('unexpected crane dimensions')
    mesh = Mesh(part)
    fn = dock_frames._dock_base if part['name'] == dock_frames.BASE else dock_frames._dock_top
    fn(part, mesh)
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
    layers = defaultdict(list)
    for part in parts:
        if part['name'] == SHED:
            faces = _shed(part, field)
            faces = desert_caps.build([part], faces, field) or faces
        elif part['name'] == SEA:
            faces = _seawall(part)
        else:
            faces = _crane(part)
        if not faces:
            raise ValueError('missing component geometry')
        _append(layers, faces)
    return {name: np.concatenate(values).astype('<f4') for name, values in layers.items()}

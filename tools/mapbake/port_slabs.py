"""Separate two reviewed Erangel port families before rebuilding their meshes."""
from collections import Counter, defaultdict
import math

import numpy as np
from engine.envelopes import build_upper_envelopes
from engine.meshkit import extrude
from engine.roofs import build_roofs
from engine.solids import Mesh, footprint
from engine.walls import build_buildings
from tiled_pipeline import architecture
from tiled_pipeline.export import indexed

DOCK = 'modularRoad_dock_'
CRANE = {'SM_Baltic_Crane_01_Base', 'SM_Baltic_Crane_01_Top'}
MAIN = Counter({'Baltic_Street_light_a': 4, 'ConcreteDolo_06': 2,
    'SM_Baltic_Crane_01_Base': 1, 'SM_Baltic_Crane_01_Top': 1,
    'SM_Baltic_HS_Substation': 1, 'SM_Baltic_MetalDeck': 2,
    'SM_Tiger_Forklift1': 1, 'modularRoad_dock_01b': 10,
    'modularRoad_dock_02': 205, 'modularRoad_dock_03': 7,
    'modularRoad_dock_03b': 7, 'modularRoad_dock_04': 1,
    'modularRoad_dock_05': 2, 'modularRoad_dock_05d': 6,
    'modularRoad_dock_06': 1, 'modularRoad_dock_07': 26,
    'modularRoad_wall_02': 16, 'modularRoad_wall_04': 23})
WAREHOUSE = Counter({'SM_Baltic_HS_Warehouse_02': 2,
    'SM_Baltic_HS_Warehouse_02_Platform_01': 2,
    'SM_Baltic_Roof_Sheet_01': 50, 'SM_Baltic_Roof_Sheet_02': 32,
    'SM_Baltic_Roof_Sheet_03': 42, 'modularRoad_dock_01b': 4,
    'modularRoad_dock_02': 39, 'modularRoad_dock_07': 19,
    'modularRoad_wall_02': 12, 'modularRoad_wall_04': 24})


def _valid(part):
    t = part.get('transform', ())
    if len(t) != 6 or not all(math.isfinite(v) for v in t):
        return False
    a, b, c, d, east, south = t
    return (4100 < east < 4480 and 7320 < south < 7500 and
            abs(a*d-b*c) > .1)


def matches(slug, parts):
    if slug != 'erangel' or not all(_valid(p) for p in parts):
        return False
    names = Counter(p.get('name') for p in parts)
    if names == MAIN:
        pivots = [p['transform'][4:] for p in parts if p['name'] in CRANE]
        return all(math.dist(p, (4408.51, 7417.81)) < .2 for p in pivots)
    if names == WAREHOUSE:
        pivots = [p['transform'][4:] for p in parts
                  if p['name'] == 'SM_Baltic_HS_Warehouse_02']
        return all(any(math.dist(p, q) < .2 for p in pivots)
                   for q in ((4204.03, 7373.76), (4252.26, 7372.33)))
    return False


def _engine(parts, field):
    if not parts:
        return {}
    data = {'instances': parts, 'bounds_m': [4100, 7320, 4480, 7500], 'doors': []}
    body = build_buildings(data, terrain_height=field.sample)
    groups, nodes = body['groups'], body['nodes']
    nodes.extend(build_upper_envelopes(groups, nodes))
    nodes.extend(build_roofs(data, groups=groups)['nodes'])
    batches, _ = architecture.batches({'groups': groups, 'nodes': nodes}, field)
    output = {}
    for (role, level), faces in batches.items():
        mesh = indexed(faces)
        if len(mesh['indices']):
            output[f'{role}_{level}'] = mesh['POSITION'][mesh['indices']].reshape(-1, 3, 3)
    return output


def _extrusions(parts, layer):
    if not parts:
        return {}
    mesh = Mesh()
    for part in parts:
        bottom, top = part['vertical_bounds_m']
        if not math.isfinite(bottom) or not math.isfinite(top) or top-bottom < .01:
            raise ValueError('invalid dock height')
        shape = footprint(part)
        if shape.is_empty or shape.area < .01:
            raise ValueError('missing dock footprint')
        extrude(mesh, shape, bottom=bottom, top=top)
    if not mesh.indices:
        raise ValueError('empty dock geometry')
    return {layer: np.asarray(mesh.positions, dtype='<f4')[mesh.indices].reshape(-1, 3, 3)}


def _decks(parts):
    return _extrusions(parts, 'deck_0')


def _clusters(parts):
    warehouses = [p for p in parts if p['name'] == 'SM_Baltic_HS_Warehouse_02']
    if not warehouses:
        return [[p] for p in parts]
    clusters = [[] for _ in warehouses]
    for part in parts:
        pivot = part['transform'][4:]
        index = min(range(len(warehouses)),
                    key=lambda i: math.dist(pivot, warehouses[i]['transform'][4:]))
        clusters[index].append(part)
    return clusters


def build(parts, old, field):
    if not matches('erangel', parts) or not old:
        raise ValueError('unsupported port group or missing original layers')
    docks = [p for p in parts if p['name'].startswith(DOCK)]
    cranes = [p for p in parts if p['name'] in CRANE]
    walls = [p for p in parts if p['name'].startswith('modularRoad_wall_')]
    regular = [p for p in parts if not p['name'].startswith((DOCK, 'modularRoad_wall_'))
               and p['name'] not in CRANE]
    layers = defaultdict(list)
    outputs = [_decks(docks), _extrusions(walls, 'wall_0'), _engine(cranes, field)]
    outputs.extend(_engine(cluster, field) for cluster in _clusters(regular))
    for output in outputs:
        for name, faces in output.items():
            if len(faces):
                layers[name].append(faces)
    return {name: np.concatenate(items).astype('<f4') for name, items in layers.items()}

"""Rebuild the reviewed Sanhok dock family as separate physical structures."""
from collections import Counter, defaultdict
import math

import numpy as np
from engine.envelopes import build_upper_envelopes
from engine.meshkit import extrude
from engine.roofs import build_roofs
from engine.solids import Mesh as Solid, footprint
from engine.walls import build_buildings
from tiled_pipeline import architecture
from tiled_pipeline.export import indexed

from cranes import crane
from forms import Mesh
from warehouse_pads import relabel

DOCK = 'Dock_Blockout'
SHIP = 'SM_DES_Ship_Tango'
BASE = 'Savage_Dock_Crane_01_Base'
TOP = 'Savage_Dock_Crane_01_Top'
GANTRY = 'Savage_Gantry_Crane'
WHEELS = 'Savage_Gantry_Crane_Wheels'
COUNTS = {DOCK: 1, SHIP: 1, BASE: 2, TOP: 2, GANTRY: 1, WHEELS: 2,
          'SM_DES_Broken_Wall_Concrete_01': 13, 'SM_DES_Broken_Wall_Concrete_02': 4,
          'SM_DES_Broken_Wall_Concrete_03': 28, 'SM_DES_Broken_Wall_Concrete_04': 11,
          'SM_DES_Broken_Wall_Concrete_05': 23, 'Desert_Forklift_01': 11,
          'SM_DES_Bootcamp_Addon_02': 7, 'SM_Des_Bootcamp_Warehouse_Floor_01': 3,
          'SM_DES_Unique_Bootcamp_Addon_01': 1, 'Savage_ShipRamp': 2,
          'Savage_ShipRampSmall': 2}


def _in_dock(part):
    t = part['transform']
    return (len(t) == 6 and all(map(math.isfinite, t))
            and 3240 < t[4] < 3370 and 3350 < t[5] < 3570)


def matches(slug, parts):
    if slug != 'sanhok' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        if not all(map(_in_dock, parts)):
            return False
        dock = next(p for p in parts if p['name'] == DOCK)
        return math.dist(dock['transform'][4:], (3329.86, 3478.87)) < .1
    except (TypeError, ValueError, KeyError):
        return False


def _engine(parts, field):
    data = {'instances': parts, 'bounds_m': [3200, 3300, 3400, 3600], 'doors': []}
    body = build_buildings(data, terrain_height=field.sample)
    groups = body['groups']
    nodes = body['nodes']
    nodes.extend(build_upper_envelopes(groups, nodes))
    nodes.extend(build_roofs(data, groups=groups)['nodes'])
    batches, _ = architecture.batches({'groups': groups, 'nodes': nodes}, field)
    result = {}
    for (role, level), faces in batches.items():
        mesh = indexed(faces)
        if len(mesh['indices']):
            result[f'{role}_{level}'] = mesh['POSITION'][mesh['indices']].reshape(-1, 3, 3)
    return result


def _dock(part):
    # Only authored roof facets identify elevated dock surfaces. The much larger
    # footprint is a blockout volume and must not become an overhead roof.
    mesh = Solid()
    top = part['vertical_bounds_m'][1]
    for facet in part['roof_facets']:
        extrude(mesh, footprint(facet), bottom=top-.35, top=top)
    if not mesh.indices:
        raise ValueError('dock has no authored surface facets')
    return {'deck_0': np.asarray(mesh.positions, dtype='<f4')[mesh.indices].reshape(-1, 3, 3)}


def _gantry(part, mesh):
    x0, z0, low, x1, z1, top = part['local_bounds_m']
    # Two open side frames support the beam across the long z span.
    for z in (z0+2, z1-2):
        for x in (x0+1, x1-1):
            mesh.beam((x, low, z), (x, top-1, z), .65)
        mesh.beam((x0+1, low, z), (x1-1, top-1, z), .35)
    for x in (x0+1, x1-1):
        mesh.beam((x, top-1, z0+2), (x, top-1, z1-2), .65)


def _industrial(part):
    mesh = Mesh(part)
    if part['name'] == GANTRY:
        _gantry(part, mesh)
    elif part['name'] == WHEELS:
        x0, z0, low, x1, z1, top = part['local_bounds_m']
        for z in (z0+2, z1-2):
            mesh.box((x0, low, z-1), (x1, min(top, low+1.2), z+1))
    else:
        alias = 'SM_Crane_Tower' if part['name'] == BASE else 'SM_Tiger_Dock_Crane_01_Top1'
        crane({**part, 'name': alias}, mesh)
    return {name: mesh.faces(name) for name in mesh.layers}


def _structures(parts, field):
    equipment = {DOCK, BASE, TOP, GANTRY, WHEELS}
    yield _engine([p for p in parts if p['name'] not in equipment | {SHIP}], field)
    yield _engine([p for p in parts if p['name'] == SHIP], field)
    for p in parts:
        if p['name'] in equipment:
            yield _dock(p) if p['name'] == DOCK else _industrial(p)


def build(parts, old, field):
    if not matches('sanhok', parts):
        raise ValueError('unsupported dock group')
    if not isinstance(old, dict) or not old:
        raise ValueError('missing old group layers')
    layers = defaultdict(list)
    for output in _structures(parts, field):
        for name, faces in output.items():
            if len(faces):
                layers[name].append(faces)
    if not layers:
        raise ValueError('empty dock reconstruction')
    result = {name: np.concatenate(items).astype('<f4') for name, items in layers.items()}
    return relabel(parts, result)

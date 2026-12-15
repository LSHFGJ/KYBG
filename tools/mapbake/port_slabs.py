"""Separate reviewed Erangel port families before rebuilding their meshes."""
from collections import Counter, defaultdict
from itertools import product
import math

import numpy as np
from engine.envelopes import build_upper_envelopes
from engine.meshkit import extrude
from engine.roofs import build_roofs
from engine.solids import Mesh, footprint
from engine.walls import build_buildings
from tiled_pipeline import architecture
from tiled_pipeline.export import indexed
from cranes import crane
from forms import Mesh as Frame

from quay_sites import (DOCK, CRANE, MAIN, WAREHOUSE, EAST_PORT, EAST_CRANES,
                        NORTH_PORT, WEST_PORT, _valid, _site_match, matches)


def _bounds(parts):
    points = []
    for part in parts:
        a, b, c, d, east, south = part['transform']
        x0, z0, _, x1, z1, _ = part['local_bounds_m']
        points.extend((east+a*x+c*z, south+b*x+d*z)
                      for x in (x0, x1) for z in (z0, z1))
        points.extend(point for ring in part['outlines'] for point in ring)
    coords = np.asarray(points)
    return [*coords.min(axis=0).tolist(), *coords.max(axis=0).tolist()]

def _engine(parts, field):
    if not parts:
        return {}
    legacy = all(4100 < p['transform'][4] < 4480 and
                 7320 < p['transform'][5] < 7500 for p in parts)
    bounds = [4100, 7320, 4480, 7500] if legacy else _bounds(parts)
    data = {'instances': parts, 'bounds_m': bounds, 'doors': []}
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

def _crane_bounds(part):
    bounds = list(part['local_bounds_m'])
    padding = max(.35, .06 * min(bounds[i+3]-bounds[i] for i in range(3)) + .05)
    for i in range(3):
        margin = min(padding, (bounds[i+3]-bounds[i])*.2)
        bounds[i] += margin
        bounds[i+3] -= margin
    return bounds
def _crane(part):
    if part['name'] == 'SM_Baltic_Crane_01_Top':
        return _baltic_top(part)
    bounds = _crane_bounds(part)
    mesh = Frame(part)
    crane({**part, 'name': EAST_CRANES[part['name']], 'local_bounds_m': bounds}, mesh)
    return {name: mesh.faces(name) for name in mesh.layers}
def _baltic_top(part):
    mesh = Frame(part)
    _, z0, low, _, z1, high = part['local_bounds_m']
    low, high, z0, z1 = low+.15, high-.15, z0+.3, z1-.3
    # Source sections place the mast around the pivot and the long jib at 39 m.
    for x, z in product((-1.4, 1.4), repeat=2):
        mesh.beam((x, low, z), (x, high, z), .18)
    for y in (low, 25.1, 34.65, 39.05, 49.55, high):
        for v in (-1.4, 1.4):
            mesh.beam((-1.4, y, v), (1.4, y, v), .16)
            mesh.beam((v, y, -1.4), (v, y, 1.4), .16)
    mesh.beam((-1.4, low, 0), (1.4, low, 0), .2)
    mesh.beam((-1.4, high, 0), (1.4, high, 0), .16)
    for x in (-1.4, 1.4):
        for y in (39.05, 39.8):
            mesh.beam((x, y, z0), (x, y, z1), .18)
        for i in range(10):
            za, zb = z0+(z1-z0)*i/10, z0+(z1-z0)*(i+1)/10
            mesh.beam((x, 39.05, za), (x, 39.8, zb), .12)
    for z in (z0, z1):
        mesh.beam((0, high, 0), (0, 39.8, z), .12)
    return {'wall_0': mesh.faces('wall_0')}
def _crane_junction(base, top):
    bx0, _, _, bx1, _, by1 = _crane_bounds(base)
    x0, z0, y0, x1, z1, y1 = _crane_bounds(top)
    jib_y = top['local_bounds_m'][2] + .15
    base_y = base['origin_height_m'] + by1 - top['origin_height_m']
    xm = (x0+x1)/2
    lower = Frame(base)
    lower.beam((bx0, by1, 0), (bx1, by1, 0), .35)
    upper = Frame(top)
    upper.beam((0, base_y, 0), (0, jib_y, 0), .4)
    upper.beam((x0*.4+xm*.6, jib_y, 0), (x1*.4+xm*.6, jib_y, 0), .35)
    return {'wall_0': np.concatenate((lower.faces('wall_0'), upper.faces('wall_0')))}
def _crane_joint(parts):
    base = [p for p in parts if p['name'] == 'SM_Baltic_Crane_01_Base']
    top = [p for p in parts if p['name'] == 'SM_Baltic_Crane_01_Top']
    if len(base) == len(top) == 1:
        return _crane_junction(base[0], top[0])
    return {}

def _east_port(parts, field):
    docks = [p for p in parts if p['name'].startswith(DOCK)]
    solids = [p for p in parts if p['name'].startswith(('SM_Baltic_Ex_Levee_',
                                                         'modularRoad_wall_'))]
    tower = [p for p in parts if p['name'] == 'Baltic_HS_Tower' or
             p['name'].startswith('SM_Baltic_Roof_Sheet_')]
    outputs = [_decks(docks), _extrusions(solids, 'wall_0'), _engine(tower, field)]
    outputs.extend(_crane(p) for p in parts if p['name'] in EAST_CRANES)
    outputs.append(_crane_joint(parts))
    return outputs
def _walkway(part, field):
    mesh = Frame(part)
    x0, z0, low, x1, z1, top = part['local_bounds_m']
    mesh.box((x0, top-.2, z0), (x1, top, z1), role='deck')
    for x, z in product((1., 3., 5.), (-.5, -1.5)):
        world = mesh.world([(x, 0, z)])[0]
        ground = float(field.sample(world[0], world[2])) - part['origin_height_m']
        if not math.isfinite(ground):
            continue
        bottom = max(low, ground-.2)
        if bottom < top-.2:
            mesh.box((x-.1, bottom, z-.1), (x+.1, top-.2, z+.1))
    return {name: mesh.faces(name) for name in mesh.layers}

def _tower_support(part, tower, field):
    if not len(tower.get('wall_0', ())):
        return {}
    points = tower['wall_0'].reshape(-1, 3)
    height = points[:, 1].min()
    bottom = points[abs(points[:, 1]-height) < .001][:, (0, 2)]
    lo, hi = bottom.min(axis=0), bottom.max(axis=0)
    a, b, c, d, east, south = part['transform']
    inverse = np.linalg.inv([[a, b], [c, d]])
    mesh = Frame(part)
    for x, z in product((lo[0], hi[0]), (lo[1], hi[1])):
        point = bottom[np.argmin(np.sum((bottom-[x, z])**2, axis=1))]
        ground = float(field.sample(*point))
        if not math.isfinite(ground) or ground >= height:
            continue
        px, pz = (point-[east, south]) @ inverse
        y0 = ground-.35-part['origin_height_m']
        y1 = height+.08-part['origin_height_m']
        mesh.box((px-.15, y0, pz-.15), (px+.15, y1, pz+.15))
    return {name: mesh.faces(name) for name in mesh.layers}
def _posts(parts):
    frames = []
    for part in parts:
        mesh = Frame(part)
        x0, z0, low, x1, z1, top = part['local_bounds_m']
        for x in (x0+.15, x1-.15):
            for z in (z0+.15, z1-.15):
                mesh.box((x-.15, low, z-.15), (x+.15, top-.3, z+.15))
        frames.append(mesh.faces('wall_0'))
    return np.concatenate(frames)

def _open_warehouse(parts, field):
    output = _roofs(parts, field)
    output['wall_0'] = _posts(parts)
    return output

def _north_base(parts):
    docks = [p for p in parts if p['name'].startswith(DOCK)]
    floors = [p for p in parts if p['name'].endswith('Warehouse_04_Floor')]
    solids = [p for p in parts if p['name'].startswith(('SM_Baltic_Ex_Levee_',
                  'SM_Baltic_HS_Dock_B', 'SM_Baltic_Marina_Ground'))]
    return _decks(docks + floors), _extrusions(solids, 'wall_0')

def _north_port(parts, field):
    warehouse = [p for p in parts if p['name'] == 'SM_Baltic_HS_Warehouse_04']
    tower = [p for p in parts if p['name'] == 'SM_Baltic_Ex_Tower_01']
    outputs = [*_north_base(parts), _open_warehouse(warehouse, field)]
    tower_output = {k: v for k, v in _engine(tower, field).items()
                    if not k.startswith('slab_')}
    outputs.append(_limit_height(tower_output, tower[0]['vertical_bounds_m']))
    outputs.append(_tower_support(tower[0], tower_output, field))
    outputs.extend(_walkway(p, field) for p in parts if p['name'] == 'Baltic_SM_Walkway_Elevated6m')
    return outputs

def _guard_groups(parts):
    guards = [p for p in parts if p['name'] == 'SM_Baltic_HS_GuardPost_01']
    groups = [[p] for p in guards]
    for part in parts:
        if part['name'].startswith('SM_Baltic_Roof_Sheet_'):
            index = min(range(len(guards)), key=lambda i: math.dist(
                part['transform'][4:], guards[i]['transform'][4:]))
            groups[index].append(part)
    return groups

def _guard(group, field):
    result = _roofs(group, field)
    result['wall_0'] = _posts(group[:1])
    return result

def _limit_height(output, bounds):
    low, high = bounds
    for name, faces in output.items():
        faces[:, :, 1] = np.clip(faces[:, :, 1], low, high)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                       faces[:, 2]-faces[:, 0]), axis=1)
        output[name] = faces[area > 1e-6]
    return output

def _roofs(parts, field):
    output = {k: v for k, v in _engine(parts, field).items() if k.startswith('roof_')}
    low = min(p['vertical_bounds_m'][0] for p in parts)
    high = max(p['vertical_bounds_m'][1] for p in parts)
    return _limit_height(output, (low, high))

def _prison_wall(part, field):
    return _limit_height(_engine([part], field), part['vertical_bounds_m'])

def _west_port(parts, field):
    docks = [p for p in parts if p['name'].startswith(DOCK)]
    solid_names = ('SM_Baltic_Ex_Levee_', 'SM_Baltic_HS_Dock_B',
                   'SM_Baltic_Marina_Ground', 'modularRoad_wall_')
    solids = [p for p in parts if p['name'].startswith(solid_names)]
    outputs = [_decks(docks), _extrusions(solids, 'wall_0')]
    outputs.extend(_guard(group, field) for group in _guard_groups(parts))
    outputs.extend(_prison_wall(p, field) for p in parts
                   if p['name'].startswith('SM_BaltIc_Prison_OutWall'))
    return outputs


def _combine(outputs):
    layers = defaultdict(list)
    for output in outputs:
        for name, faces in output.items():
            if len(faces):
                layers[name].append(faces)
    return {name: np.concatenate(items).astype('<f4') for name, items in layers.items()}


def _split_legacy(parts):
    docks, cranes, walls, regular = [], [], [], []
    for part in parts:
        name = part['name']
        if name.startswith(DOCK):
            docks.append(part)
        elif name in CRANE:
            cranes.append(part)
        elif name.startswith('modularRoad_wall_'):
            walls.append(part)
        else:
            regular.append(part)
    return docks, cranes, walls, regular

def _legacy_port(parts, field):
    docks, cranes, walls, regular = _split_legacy(parts)
    outputs = [_decks(docks), _extrusions(walls, 'wall_0')]
    outputs.extend(_crane(part) for part in cranes)
    outputs.append(_crane_joint(cranes))
    outputs.extend(_engine(cluster, field) for cluster in _clusters(regular))
    return _combine(outputs)

def build(parts, old, field):
    if not matches('erangel', parts) or not old:
        raise ValueError('unsupported port group or missing original layers')
    names = Counter(p['name'] for p in parts)
    for counts, builder in ((EAST_PORT, _east_port), (NORTH_PORT, _north_port),
                            (WEST_PORT, _west_port)):
        if names == counts:
            return _combine(builder(parts, field))
    return _legacy_port(parts, field)

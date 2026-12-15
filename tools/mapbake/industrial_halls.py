"""Separate the two confirmed Erangel warehouse assemblies before rebuilding."""
from collections import Counter, defaultdict

import numpy as np
from engine import grouping, roofs, walls
from tiled_pipeline import architecture
from tiled_pipeline.export import indexed

from buildings import rebuild_hall
from forms import Mesh
from pitched import build as pitch_hall

SMALL = 'SM_Baltic_HS_WareHouse_01'
LARGE = 'SM_Baltic_HS_Warehouse_02'
PLATFORM = 'SM_Baltic_HS_Warehouse_02_Platform_01'
METAL = 'SM_Baltic_HS_WareHouse_01_metal01'
SHEETS = tuple(f'SM_Baltic_Roof_Sheet_0{i}' for i in (1, 2, 3))
EXPECTED = (Counter({SMALL: 1, METAL: 12, SHEETS[0]: 3, SHEETS[1]: 25, SHEETS[2]: 45}),
            Counter({LARGE: 1, PLATFORM: 1, SHEETS[0]: 25, SHEETS[1]: 16, SHEETS[2]: 21}))
ROOF_THICKNESS = .08


def split_parts(parts):
    bodies = [next(p for p in parts if p['name'] == name) for name in (SMALL, LARGE)]
    centers = [np.asarray(p['transform'][4:6], dtype=float) for p in bodies]
    result = [[], []]
    for part in parts:
        point = np.asarray(part['transform'][4:6], dtype=float)
        distances = [np.linalg.norm(point - center) for center in centers]
        result[int(distances[1] < distances[0])].append(part)
    return result


def _placement(parts):
    small, large, platform = (next(p for p in parts if p['name'] == name)
                              for name in (SMALL, LARGE, PLATFORM))
    a, b, c = (np.asarray(p['transform'], dtype=float) for p in (small, large, platform))
    sites = ((6096.1, 4883.57), (7193.37, 4437.42))
    if not .97 < np.linalg.det(a[:4].reshape(2, 2)) < 1.03:
        return False
    if not np.allclose(a[:4], b[:4], atol=.01) or not np.allclose(c, b, atol=.03):
        return False
    if min(np.linalg.norm(a[4:] - site) for site in sites) > .5:
        return False
    return 26 < np.linalg.norm(b[4:] - a[4:]) < 28


def matches(slug, parts):
    if slug != 'erangel' or Counter(p['name'] for p in parts) != sum(EXPECTED, Counter()):
        return False
    transforms = [np.asarray(p['transform'], dtype=float) for p in parts]
    if any(t.shape != (6,) or not np.isfinite(t).all() for t in transforms):
        return False
    if not _placement(parts):
        return False
    return tuple(Counter(p['name'] for p in g) for g in split_parts(parts)) == EXPECTED


def _layers(nodes, group, field):
    batches, _ = architecture.batches({'nodes': nodes, 'groups': [group]}, field)
    layers = {}
    for (role, level), faces in batches.items():
        mesh = indexed(faces)
        if len(mesh['indices']):
            layers[f'{role}_{level}'] = mesh['POSITION'][mesh['indices']].reshape(-1, 3, 3)
    return layers


def _large(parts, field):
    group = grouping.group_record(0, parts)
    group.update(doors=[], fixtures=[], details=[], storeys=[])
    nodes = []
    walls.describe_group(group, [], nodes=nodes, tallies=Counter(), terrain_height=field.sample)
    if not group['storeys']:
        return None
    bounds = group['outline'].bounds
    nodes.extend(roofs.build_roofs({'bounds_m': bounds}, groups=[group])['nodes'])
    return pitch_hall(parts, _layers(nodes, group, field))


def _clean(layers):
    result = {}
    for name, arrays in layers.items():
        faces = np.concatenate(arrays).astype('<f4')
        normal = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        faces = faces[np.linalg.norm(normal, axis=1) > 1e-6]
        if len(faces):
            result[name] = faces
    return result


def _roof_underside(layers):
    for name, faces in list(layers.items()):
        if not name.startswith('roof_'):
            continue
        normals = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        bottom = faces[normals[:, 1] > 1e-6, ::-1].copy()
        bottom[:, :, 1] -= ROOF_THICKNESS
        layers[name] = np.concatenate((faces, bottom))


def _original_structure(group, field):
    copy = dict(group, storeys=[])
    nodes = []
    walls.describe_group(copy, copy['doors'], nodes=nodes, tallies=Counter(), terrain_height=field.sample)
    prefix = (f"{copy['id']}_wall_L", f"{copy['id']}_slab_L")
    nodes = [n for n in nodes if n['name'].startswith(prefix)]
    nodes.extend(roofs.build_roofs({'bounds_m': copy['outline'].bounds}, groups=[copy])['nodes'])
    return _layers(nodes, copy, field)


def _remaining(old, structure):
    result = {}
    for name, faces in old.items():
        remaining = Counter(t.tobytes() for t in structure.get(name, ()))
        kept = []
        for tri in faces:
            key = tri.tobytes()
            if remaining[key]:
                remaining[key] -= 1
            else:
                kept.append(tri)
        if any(remaining.values()):
            return None
        if kept:
            result[name] = np.asarray(kept, dtype='<f4')
    if any(name not in old for name in structure):
        return None
    return result


def _supported_details(group):
    required = {'name', 'vertical_bounds_m', 'kind', 'local_bounds_m', 'transform'}
    details = group.get('details', ())
    return all(required <= p.keys() and grouping.role_of(p) == 'solid' for p in details)


def _supported_bounds(small, large):
    body = next(p for p in small if p['name'] == SMALL)
    other = next(p for p in large if p['name'] == LARGE)
    return (np.allclose(body['local_bounds_m'], [-15.64, -10.18, -1.57, 16.76, 10.23, 11.09], atol=.05)
            and np.allclose(other['local_bounds_m'], [-16.27, -8.13, -2.03, 16.27, 8.14, 10], atol=.05))


def build(parts, old, field, *, group):
    if not matches('erangel', parts) or group.get('doors') or not _supported_details(group):
        return None
    small, large = split_parts(parts)
    body = next(p for p in small if p['name'] == SMALL)
    if not _supported_bounds(small, large):
        return None
    remaining = _remaining(old, _original_structure(group, field))
    if remaining is None:
        return None
    recovered = _large(large, field)
    if not recovered:
        return None
    _roof_underside(recovered)
    mesh = Mesh(body)
    rebuild_hall(body, mesh)
    layers = defaultdict(list)
    for name in mesh.layers:
        layers[name].append(mesh.faces(name))
    for name, faces in recovered.items():
        layers[name].append(faces)
    for name, faces in remaining.items():
        layers[name].append(faces)
    return _clean(layers)

"""Restore supported Rondo Woodhouse 03 roofs and their open post frames."""
from collections import defaultdict
from math import floor, hypot

import numpy as np
from shapely import constrained_delaunay_triangles
from shapely.geometry import Polygon
from shapely.ops import unary_union
from engine.normalize import instance_record
from forms import Mesh
import woodhouse_frames
from woodhouse_frames import _frame_clear, _local_layers

ROOF = 'NE_HS_Woodhouse_03_Roof'
FLOOR = 'NE_HS_Woodhouse_03_Floor'
BEAM = 'SM_Baltic_HS_Sheed_Beam_09'
FENCE = 'NE_StoneFence_02'
NAMES = {ROOF, FLOOR, BEAM, FENCE}
BOUNDS = [-4.34, -3.95, -.19, 3.19, 3.97, 2.62]
POSTS = [(x, z) for x in (-1.935, .79) for z in (-3.37, 0., 3.35)]
FRAME_POSTS = [(2.43, -3.42), (2.43, 3.41), (-3.67, -3.48), (-3.66, 3.22)]
CELL = 16.


def _cell(point):
    return tuple(floor(v / CELL) for v in point)


def _near(grid, point):
    x, z = _cell(point)
    for i in range(x-1, x+2):
        for j in range(z-1, z+2):
            yield from grid.get((i, j), ())


def _paired(roof, base):
    r, b = np.asarray(roof['transform']), np.asarray(base['transform'])
    if not np.isfinite(np.r_[r,b,roof['origin_height_m'],base['origin_height_m']]).all():
        return False
    rm, bm = r[:4].reshape(2, 2), b[:4].reshape(2, 2)
    scale = np.linalg.norm(bm[0])
    if not .65 < scale < 1.05 or abs(np.linalg.det(bm)) < .4:
        return False
    if not np.allclose(rm, np.diag([1.313, 1.08]) @ bm, atol=.015, rtol=0):
        return False
    offset = (b[4:] - r[4:]) @ np.linalg.inv(rm)
    height = roof['origin_height_m'] - base['origin_height_m']
    return np.allclose(offset, [-.58, .71], atol=.12, rtol=0) and abs(height - 4.65*scale) < .15

def _legacy_candidate(part, close):
    floors = [p for p in close if p['name'] == FLOOR and _paired(part, p)]
    beams = sum(p['name'] == BEAM for p in close)
    fences = sum(p['name'] == FENCE for p in close)
    return [part, floors[0]] if len(floors) == 1 and beams >= 12 and fences >= 4 else None

def _candidate(part, nearby, mixed, *, frame_families):
    if part['key'] in mixed:
        return None
    point = part['transform'][4:]
    close = [p for p in nearby if hypot(*(np.asarray(p['transform'][4:])-point)) < 8]
    if sum(p['name'] == ROOF for p in close) != 1:
        return None
    legacy = _legacy_candidate(part, close)
    if legacy:
        return legacy
    frame = _frame_parts(part, close) if part['key'] in frame_families else None
    bars = woodhouse_frames.crossbars(part, frame, close) if frame else None
    return [part, *frame, *bars] if bars else None

def _frame_matrix(roof):
    transform = np.asarray(roof['transform'])
    if transform.shape != (6,) or not np.isfinite(np.r_[transform, roof['origin_height_m']]).all():
        return None
    matrix = transform[:4].reshape(2, 2)
    a, b = np.linalg.norm(matrix, axis=1)
    if not .85 < b < 1.05 or not 1.19 < a / b < 1.24 or abs(matrix[0] @ matrix[1]) > .02:
        return None
    return matrix

def _frame_parts(roof, nearby):
    matrix = _frame_matrix(roof)
    if matrix is None:
        return None
    found = []
    for target in FRAME_POSTS:
        candidates = [p for p in nearby if _frame_match(roof, p, matrix, target=target)]
        if len(candidates) != 1:
            return None
        found.append(candidates[0])
    return found if len({p['key'] for p in found}) == 4 else None

def _frame_match(roof, part, matrix, *, target):
    if part['name'] != BEAM:
        return False
    t = np.asarray(part['transform'])
    if t.shape != (6,) or not np.isfinite(np.r_[t, part['origin_height_m']]).all():
        return False
    local = (t[4:] - roof['transform'][4:]) @ np.linalg.inv(matrix)
    direction = t[:2] @ np.linalg.inv(matrix)
    return (np.linalg.norm(local - target) < .12 and np.linalg.norm(t[2:4]) < .04
            and abs(direction[0]) < .04 and 1.25 < abs(direction[1]) < 1.5
            and abs(part['origin_height_m'] - roof['origin_height_m'] + 2.5) < .12)


def _mixed_families(job, rows, models):
    mixed = set()
    allowed = {ROOF, 'SM_NE_Roof_Deco01', 'SM_VK_LumberYard_planks_roof_top'}
    for family in job.get('families', []):
        names = {uid: models[rows[uid][0]]['name'] for uid in family}
        roofs = {uid for uid, name in names.items() if name == ROOF}
        if len(roofs) > 1 or not set(names.values()) <= allowed:
            mixed.update(roofs)
    return mixed


def _index_job(job, models, grid):
    rows = dict(job.get('instances', []))
    mixed = _mixed_families(job, rows, models)
    framed = set()
    for family in job.get('families', []):
        names = [models[rows[uid][0]]['name'] for uid in family]
        if names.count(ROOF) == 1 and set(names) <= {ROOF, 'SM_NE_Roof_Deco01'}:
            framed.update(uid for uid in family if models[rows[uid][0]]['name'] == ROOF)
    roofs = []
    for uid, row in rows.items():
        model = models[row[0]]
        if model['name'] not in NAMES:
            continue
        part = instance_record(row, model, key=uid)
        grid[_cell(part['transform'][4:])].append(part)
        if model['name'] == ROOF:
            roofs.append(part)
    return roofs, mixed, framed


def collect(snapshot):
    if snapshot.slug != 'rondo':
        return
    grid, roofs, mixed, framed = defaultdict(list), [], set(), set()
    for owner, job in snapshot.jobs.items():
        found, rejected, eligible = _index_job(job, snapshot.models, grid)
        roofs.extend((owner, part) for part in found)
        mixed.update(rejected)
        framed.update(eligible)
    for owner, part in roofs:
        parts = _candidate(part, _near(grid, part['transform'][4:]), mixed, frame_families=framed)
        if parts:
            yield owner, parts


def _heights(mesh, base, field):
    positions = mesh.world([(x, 0, z) for x, z in POSTS])
    ground = np.asarray(field.sample(positions[:, 0], positions[:, 2], raw=False))
    surface = np.asarray(field.sample(positions[:, 0], positions[:, 2], raw=True))
    if ground.shape != (6,) or surface.shape != (6,) or not np.isfinite([ground, surface]).all():
        return None
    if np.any(abs(ground - base['origin_height_m']) > .9):
        return None
    if np.any(abs(surface - (mesh.origin[1] + 2.62)) > .8):
        return None
    if np.any((mesh.origin[1] - ground < 2.5) | (mesh.origin[1] - ground > 5.5)):
        return None
    return ground - mesh.origin[1]


def _post_clear(mesh, layers, feet):
    for xz, foot in zip(POSTS, feet):
        x, z = xz
        bounds = mesh.world([(x+dx, y, z+dz) for dx in (-.12,.12)
                             for dz in (-.12,.12) for y in (foot+.12,-.05)])
        low, high = bounds.min(axis=0), bounds.max(axis=0)
        for name, faces in layers.items():
            if not name.startswith(('wall_', 'roof_', 'deck_', 'slab_', 'stair_')) or not len(faces):
                continue
            lo, hi = np.min(faces,axis=1), np.max(faces,axis=1)
            if np.any(np.all((hi > low) & (lo < high),axis=1)):
                return False
    return True


def _coverage(layers, mesh):
    shapes = []
    for name, faces in layers.items():
        if not name.startswith(('roof_', 'deck_', 'slab_')) or not len(faces):
            continue
        heights = faces[:,:,1]
        mask = (heights.max(axis=1) >= mesh.origin[1]-.1) & (heights.min(axis=1) <= mesh.origin[1]+2.72)
        for tri in faces[mask]:
            shape = Polygon(tri[:, (0,2)])
            if shape.area > .0001:
                shapes.append(shape)
    return unary_union(shapes)


def _roof_polygon(mesh, poly, edge):
    if poly.geom_type != 'Polygon' or poly.area < .001:
        return
    inverse = np.linalg.inv(mesh.basis)
    for tri in constrained_delaunay_triangles(poly).geoms:
        coords = np.asarray(tri.exterior.coords)[:3]
        points = np.column_stack((coords[:,0], np.full(3,mesh.origin[1]), coords[:,1]))
        points = (points-mesh.origin) @ inverse
        points[:,1] = 2.62 * (points[:,0]-edge)/(-.58-edge)
        mesh.triangle(points, role='roof')
        mesh.triangle(points[::-1]-[0,.08,0], role='roof')


def _make_roof(mesh, layers):
    covered = _coverage(layers, mesh)
    for edge in (-2.95, 1.79):
        local = [(edge,0.,-3.94),(-.58,2.62,-3.94),(-.58,2.62,3.93),(edge,0.,3.93)]
        world = mesh.world(local)
        shape = Polygon(world[:, (0,2)]).difference(covered)
        polygons = [shape] if shape.geom_type == 'Polygon' else getattr(shape, 'geoms', [])
        for poly in polygons:
            _roof_polygon(mesh, poly, edge)


def _result(mesh):
    result = {}
    for name in ('roof_0', 'wall_0'):
        faces = mesh.faces(name)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        result[name] = faces[area > 1e-7]
    return result if all(len(faces) for faces in result.values()) else None

def _frame_survey(parts, mesh, field):
    positions = mesh.world([(x, 0, z) for x, z in POSTS])
    posts = np.asarray([p['transform'][4:] for p in parts[1:5]])
    ground = np.asarray(field.sample(posts[:, 0], posts[:, 1], raw=False))
    surface = np.asarray(field.sample(positions[:, 0], positions[:, 2], raw=True))
    if ground.shape != (4,) or surface.shape != (6,) or not np.isfinite(ground).all() or not np.isfinite(surface).all():
        return False
    if np.any((mesh.origin[1] - ground < 2.5) | (mesh.origin[1] - ground > 5.5)):
        return False
    if np.any(abs(surface - (mesh.origin[1] + 2.62)) > .8):
        return False
    return True

def _frame_roof(parts, layers, field):
    part = parts[0]
    posts = _frame_parts(part, parts[1:5])
    if not posts or not woodhouse_frames.crossbars(part, posts, parts[5:]):
        return None
    if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.02, rtol=0):
        return None
    mesh = Mesh(part)
    if not _frame_survey(parts, mesh, field):
        return None
    local = _local_layers(layers, mesh)
    if not _frame_clear(mesh, local):
        return None
    supports = woodhouse_frames.build(parts, layers, field)
    if supports is None:
        return None
    _make_roof(mesh, local)
    faces = mesh.faces('roof_0')
    faces = faces[np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 1e-7]
    result = {'wall_0': supports}
    if len(faces):
        result['roof_0'] = faces
    return result


def restore(parts, layers, field):
    if len(parts) == 7 and parts[0].get('name') == ROOF:
        return _frame_roof(parts, layers, field)
    return _restore_legacy(parts, layers, field)

def _restore_legacy(parts, layers, field):
    if len(parts) != 2 or parts[0].get('name') != ROOF or parts[1].get('name') != FLOOR:
        return None
    part, base = parts
    if not _paired(part, base) or not np.allclose(part['local_bounds_m'], BOUNDS, atol=.02, rtol=0):
        return None
    mesh = Mesh(part)
    feet = _heights(mesh, base, field)
    if feet is None or not _post_clear(mesh, layers, feet):
        return None
    _make_roof(mesh, layers)
    if not len(mesh.faces('roof_0')):
        return None
    for (x,z), foot in zip(POSTS, feet):
        mesh.box((x-.1, foot-.03, z-.1), (x+.1, 0., z+.1))
    return _result(mesh)

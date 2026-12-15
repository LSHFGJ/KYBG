"""Restore the nine surveyed individual roof sheets of Sanhok's shack 02."""
from collections import Counter, defaultdict
from math import floor

import numpy as np
from engine.normalize import instance_record
from shapely.geometry import MultiPoint

from forms import Mesh

BASE = 'SM_DES_Town_Shack_02_Base'
SHEET = 'SM_DES_Town_Roof_Sheet_'
SLOTS = (('01', -1.58, -1.31, 4.58, -1), ('03', -1.69, -3.06, 4.51, -1),
         ('01', 1.70, -2.88, 4.16, 1), ('03', 1.94, -1.16, 4.03, 1),
         ('01', -2.35, 1.18, 4.19, -1), ('01', -2.35, 4.55, 4.17, -1),
         ('03', -1.69, 2.84, 4.49, -1), ('01', 2.04, 4.94, 3.98, 1),
         ('03', 1.10, 3.27, 4.42, 1))
BASE_BOUNDS = (-2.28, -2.83, -3., 1.58, 4.93, .5)
SHEET_BOUNDS = {'01': (-1.12, -.94, -.07, 1.11, .94, .11),
                '03': (-1.32, -.81, -.07, 1.33, .81, .05)}
CELL = 16.


def _cell(part):
    x, z = part['transform'][4:]
    return floor(x / CELL), floor(z / CELL)


def _candidates(base, grid):
    x, z = _cell(base)
    for i in range(x - 1, x + 2):
        for j in range(z - 1, z + 2):
            yield from grid.get((i, j), ())


def _slot(base, panel):
    bt = np.asarray(base['transform'], float)
    pt = np.asarray(panel['transform'], float)
    matrix = bt[:4].reshape(2, 2)
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.004, rtol=0):
        return None
    inv = np.linalg.inv(matrix)
    xy = (pt[4:] - bt[4:]) @ inv
    relative = pt[:4].reshape(2, 2) @ inv
    delta = panel['origin_height_m'] - base['origin_height_m']
    for idx, (name, x, z, height, sign) in enumerate(SLOTS):
        expected = np.diag([sign * .9, sign])
        if (panel['name'] == SHEET + name and np.linalg.norm(xy - [x, z]) < .08
                and abs(delta - height) < .08
                and np.allclose(relative, expected, atol=.04, rtol=0)):
            return idx
    return None


def _match(base, candidates):
    slots = defaultdict(list)
    for panel in candidates:
        index = _slot(base, panel)
        if index is not None:
            slots[index].append(panel)
    if len(slots) != len(SLOTS) or any(len(v) != 1 for v in slots.values()):
        return None
    return [base] + [slots[i][0] for i in range(len(SLOTS))]


def _index(snapshot):
    bases, grid = [], defaultdict(list)
    for owner, job in snapshot.jobs.items():
        for uid, row in job.get('instances', []):
            model = snapshot.models[row[0]]
            if model['name'] not in (BASE, SHEET + '01', SHEET + '03'):
                continue
            part = instance_record(row, model, key=uid)
            if model['name'] == BASE:
                bases.append((owner, part))
            else:
                grid[_cell(part)].append(part)
    return bases, grid


def _unique(groups):
    counts = Counter(part['key'] for _, parts in groups if parts for part in parts[1:])
    for owner, parts in groups:
        if parts and all(counts[p['key']] == 1 for p in parts[1:]):
            yield owner, parts


def collect(snapshot):
    if snapshot.slug != 'sanhok':
        return
    bases, grid = _index(snapshot)
    groups = [(owner, _match(base, _candidates(base, grid))) for owner, base in bases]
    yield from _unique(groups)


def _local_x(base, world):
    matrix = np.asarray(base['transform'][:4]).reshape(2, 2)
    return (np.asarray(world) - base['transform'][4:]) @ np.linalg.inv(matrix)


def _plane(base, panels):
    x = np.array([_local_x(base, p['transform'][4:])[0] for p in panels])
    height = np.array([p['origin_height_m'] - base['origin_height_m'] for p in panels])
    design = np.column_stack((x, np.ones(len(x))))
    coefficients = np.linalg.lstsq(design, height, rcond=None)[0]
    if np.max(np.abs(design @ coefficients - height)) > .08:
        raise ValueError('inconsistent roof heights')
    return coefficients


def _planes(parts):
    left = _plane(parts[0], [parts[i+1] for i in (0, 1, 4, 5, 6)])
    right = _plane(parts[0], [parts[i+1] for i in (2, 3, 7, 8)])
    if not (.40 < left[0] < .60 and -.56 < right[0] < -.36):
        raise ValueError('inconsistent roof pitch')
    return left, right


def _sheet(base, part, plane):
    x, z, _, X, Z, _ = part['local_bounds_m']
    mesh = Mesh(part)
    corners = np.array([(x, 0, z), (X, 0, z), (X, 0, Z), (x, 0, Z)], dtype=float)
    local = _local_x(base, mesh.world(corners)[:, ::2])
    corners[:, 1] = (base['origin_height_m'] + plane[0] * local[:, 0] + plane[1]
                     - .06 - part['origin_height_m'])
    mesh.panel(corners, .12)
    return mesh.faces('roof_0')


def _solids(parts, planes):
    solids = []
    for i, part in enumerate(parts[1:]):
        plane = planes[0] if SLOTS[i][-1] < 0 else planes[1]
        solids.append(('roof_0', _sheet(parts[0], part, plane)))
    mesh = Mesh(parts[0])
    for x, z in ((-2.28, -2.83), (1.58, -2.83), (-2.28, 4.93), (1.58, 4.93)):
        slope, intercept = planes[0] if x < 0 else planes[1]
        height = slope * x + intercept - .04
        mesh.box((x-.06, .51, z-.06), (x+.06, height, z+.06))
    faces = mesh.faces('wall_0')
    solids.extend(('wall_0', faces[i:i+12]) for i in range(0, len(faces), 12))
    return solids


def _collides(solid, layers, support_top=None):
    points = solid.reshape(-1, 3)
    low, high = points.min(0), points.max(0)
    footprint = MultiPoint(points[:, ::2]).convex_hull
    for name, faces in layers.items():
        if name.lower() == 'ground' or not len(faces):
            continue
        minimum, maximum = faces.min(axis=1), faces.max(axis=1)
        nearby = np.all((maximum >= low - .01) & (minimum <= high + .01), axis=1)
        if support_top is not None:
            nearby &= maximum[:, 1] > support_top
        for face in faces[nearby]:
            if footprint.intersects(MultiPoint(face[:, ::2]).convex_hull):
                return True
    return False


def restore(parts, layers, field):
    if len(parts) != 10 or parts[0].get('name') != BASE:
        return None
    try:
        base = parts[0]
        if not np.allclose(base['local_bounds_m'], BASE_BOUNDS, atol=.02, rtol=0):
            return None
        if _match(base, parts[1:]) != parts:
            return None
        for part in parts[1:]:
            expected = SHEET_BOUNDS[part['name'][-2:]]
            if not np.allclose(part['local_bounds_m'], expected, atol=.02, rtol=0):
                return None
        solids = _solids(parts, _planes(parts))
        support_top = base['origin_height_m'] + .55
        if any(_collides(solid, layers, support_top if name == 'wall_0' else None)
               for name, solid in solids):
            return None
        return {name: np.concatenate([faces for key, faces in solids if key == name]).astype('<f4')
                for name in ('roof_0', 'wall_0')}
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

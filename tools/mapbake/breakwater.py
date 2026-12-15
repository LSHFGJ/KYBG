"""Limit the reviewed Taego lighthouse family's spurious elevated roof."""
from collections import Counter
import math

import numpy as np
from shapely.errors import GEOSException
from shapely.geometry import MultiPoint, Point, Polygon, box
from shapely.ops import unary_union

from forms import Mesh, prism
from shipyard_quay import _part_faces

TOWER = 'SM_DO_Lighthouse_01'
PREFIX = 'SM_Tiger_Shipyard_Tiger_'
POINTS = {
    TOWER: [(5232.6, 1091.66)],
    'SM_Tiger_Roof_Metal_Sheet__02': [(5179.74, 1332.77)],
    PREFIX + 'Dock01': [(5150.51, 1331.25)],
    PREFIX + 'Dock02': [(x, 1329.27) for x in
                        (5152.51, 5164.51, 5176.51, 5188.51, 5200.51,
                         5212.51, 5224.51, 5236.51, 5248.53, 5260.53,
                         5272.53, 5284.53, 5296.53, 5308.53, 5320.53)],
    PREFIX + 'breakwater01': [(5164.45, 1231.55), (5164.46, 1266.13),
                              (5164.46, 1300.72), (5164.46, 1335.30),
                              (5171.31, 1236.41), (5171.31, 1270.99),
                              (5171.31, 1305.58), (5171.31, 1340.16)],
    PREFIX + 'breakwater02': [(5164.46, 1196.96), (5171.31, 1201.83)],
    PREFIX + 'breakwater03': [(5186.46, 1133.96), (5193.31, 1138.82)],
    'SM_Tiger_SteelPlates_01': [(5161.9, 1337.78)] * 2,
    'SM_Tiger_Town_01_B': [(5182.33, 1333.79)],
}
ORIENTATIONS = {
    TOWER: (-.6428, .7661, -.7661, -.6428),
    'SM_Tiger_Roof_Metal_Sheet__02': (-.7661, .6428, -.6428, -.7661),
    PREFIX + 'Dock01': (-1, 0, 0, -.9956),
    PREFIX + 'Dock02': (-1, 0, 0, -1),
    **{PREFIX + 'breakwater' + k: (0, -1, 1, 0) for k in ('01', '02', '03')},
    'SM_Tiger_SteelPlates_01': (0, 1, -1, 0),
    'SM_Tiger_Town_01_B': (0, 1, -1, 0),
}
MAX_OTHER_HEIGHT = 7.4


def matches(slug, parts):
    if slug != 'taego' or len(parts) != 33:
        return False
    try:
        if Counter(p['name'] for p in parts) != Counter({k: len(v) for k, v in POINTS.items()}):
            return False
        points = {name: [] for name in POINTS}
        for part in parts:
            transform = part['transform']
            if len(transform) != 6 or not all(math.isfinite(v) for v in transform):
                return False
            name = part['name']
            if not np.allclose(transform[:4], ORIENTATIONS[name], atol=.002, rtol=0):
                return False
            points[name].append(transform[4:])
        return all(np.allclose(sorted(points[k]), sorted(expected), atol=.025, rtol=0)
                   for k, expected in POINTS.items())
    except (KeyError, TypeError, ValueError):
        return False


def _source_plan(tower):
    low, high = tower['vertical_bounds_m']
    if abs(low - .47) > .03 or abs(high - 34.98) > .03:
        raise ValueError('unexpected tower height')
    rings = [Polygon(ring).buffer(0) for facet in tower['roof_facets']
             for ring in facet['outlines'] if len(ring) >= 3]
    shape = unary_union(rings)
    if not shape.is_valid or not 30 < shape.area < 42:
        raise ValueError('unexpected source roof')
    if not shape.covers(Point(5232.6, 1091.66)):
        raise ValueError('missing tower roof center')
    return shape


def _old_plan(faces):
    if faces.ndim != 3 or faces.shape[1:] != (3, 3) or not len(faces):
        raise ValueError('missing roof')
    if not np.isfinite(faces).all() or abs(float(faces[:, :, 1].max()) - 35.) > .03:
        raise ValueError('unexpected roof height')
    polys = [Polygon(t[:, [0, 2]]) for t in faces]
    return unary_union([p for p in polys if p.is_valid and p.area > 1e-6])


def _clip_wall(triangle, *, limit=MAX_OTHER_HEIGHT):
    vertices = []
    for a, b in zip(triangle, np.roll(triangle, -1, axis=0)):
        if a[1] <= limit:
            vertices.append(a)
        if (a[1] < limit < b[1]) or (b[1] < limit < a[1]):
            vertices.append(a + (b-a) * ((limit-a[1]) / (b[1]-a[1])))
    return [np.array([vertices[0], vertices[i], vertices[i+1]])
            for i in range(1, len(vertices)-1)]


def _walls(parts, faces, tower):
    for part in parts:
        if part is not tower and (not math.isfinite(part['vertical_bounds_m'][1]) or
                                  part['vertical_bounds_m'][1] > MAX_OTHER_HEIGHT + .03):
            raise ValueError('unexpected non-tower height')
    outline = Polygon(tower['outlines'][0])
    if not outline.is_valid or not 50 < outline.area < 120:
        raise ValueError('unexpected tower outline')
    safe = outline.buffer(2)
    result = []
    for triangle in faces:
        projection = MultiPoint(triangle[:, [0, 2]]).convex_hull
        if triangle[:, 1].max() <= MAX_OTHER_HEIGHT or projection.intersects(safe):
            result.append(triangle)
        else:
            result.extend(_clip_wall(triangle))
    result = np.asarray(result, dtype='<f4').reshape(-1, 3, 3)
    cross = np.cross(result[:, 1] - result[:, 0], result[:, 2] - result[:, 0])
    return result[np.linalg.norm(cross, axis=1) > 1e-6]


def _seam(left, right):
    a, b = left.bounds, right.bounds
    gap = b[0] - a[2]
    if left.distance(right) > .025 or gap > .025:
        raise ValueError('disconnected dock')
    if gap < .005:
        return None
    lo, hi = max(a[1], b[1]), min(a[3], b[3])
    if gap < 0 or hi-lo < 6.2:
        raise ValueError('unsupported dock join')
    return box(a[2], lo, b[0], hi)


def _join_faces(join, *, bottom, top, role):
    x, z, end, side = join.bounds
    mesh = Mesh(dict(transform=[1, 0, 0, 1, x, z], origin_height_m=0))
    mesh.box((0, bottom, 0), (end-x, top, side-z), role=role)
    return mesh.faces(role + '_0')


def _docks(parts):
    docks = sorted((p for p in parts if p['name'] in (PREFIX + 'Dock01', PREFIX + 'Dock02')),
                   key=lambda p: p['transform'][4])
    if len(docks) != 16:
        raise ValueError('missing docks')
    shapes = [Polygon(p['outlines'][0]) for p in docks]
    meshes = [_part_faces(p) for p in docks]
    layers = {name: [m[name] for m in meshes] for name in ('deck_0', 'wall_0')}
    for a, b in zip(shapes, shapes[1:]):
        join = _seam(a, b)
        if join is not None:
            layers['deck_0'].append(_join_faces(join, bottom=3.08, top=3.3, role='deck'))
            layers['wall_0'].append(_join_faces(join, bottom=-11.12, top=3.08, role='wall'))
    result = {name: np.concatenate(items).astype('<f4') for name, items in layers.items()}
    for faces in result.values():
        cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
        if not np.isfinite(faces).all() or np.any(np.linalg.norm(cross, axis=1) <= 1e-6):
            raise ValueError('invalid dock faces')
    return result


def _trim_dock_walls(parts, faces):
    names = (PREFIX + 'Dock01', PREFIX + 'Dock02')
    docks = unary_union([Polygon(p['outlines'][0]) for p in parts if p['name'] in names]).buffer(.01)
    others = unary_union([Polygon(r).buffer(0) for p in parts if p['name'] not in names
                          for r in p['outlines'] if len(r) >= 3]).buffer(.05)
    result = []
    for triangle in faces:
        projection = MultiPoint(triangle[:, [0, 2]]).convex_hull
        if triangle[:, 1].max() > 3.31 and docks.covers(projection) and not others.intersects(projection):
            result.extend(_clip_wall(triangle, limit=3.31))
        else:
            result.append(triangle)
    result = np.asarray(result, dtype='<f4').reshape(-1, 3, 3)
    cross = np.cross(result[:, 1]-result[:, 0], result[:, 2]-result[:, 0])
    return result[np.linalg.norm(cross, axis=1) > 1e-6]


def _roof(tower, old):
    source = _source_plan(tower)
    roof = np.asarray(old['roof_4'])
    plan = _old_plan(roof)
    if plan.area < 5000 or source.difference(plan).area > .1:
        return None
    faces = prism(source, bottom=34.68, top=35.)
    cross = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    faces = faces[np.linalg.norm(cross, axis=1) > 1e-6]
    if not len(faces) or not np.isfinite(faces).all():
        return None
    return faces.astype('<f4')


def build(parts, old, field):
    if not matches('taego', parts) or not isinstance(old, dict):
        return None
    try:
        tower = next(p for p in parts if p['name'] == TOWER)
        roof = _roof(tower, old)
        if roof is None:
            return None
        if len(old.get('deck_0', ())):
            return None
        result = {**old, 'roof_4': roof}
        if 'wall_2' in old:
            result['wall_2'] = _walls(parts, old['wall_2'], tower)
        if 'wall_1' in old:
            result['wall_1'] = _trim_dock_walls(parts, old['wall_1'])
        for name, addition in _docks(parts).items():
            result[name] = np.concatenate((old[name], addition)) if name in old else addition
        return result
    except (KeyError, TypeError, ValueError, IndexError, StopIteration, GEOSException):
        return None

"""Repair the raised cap of the surveyed Erangel factory family."""
from collections import Counter
import hashlib
import json

import numpy as np
from shapely.geometry import Polygon

from forms import Mesh
from survey import heights

PREFIX = 'SM_Baltic_Unique_Factory_01'
MAIN = PREFIX
CHIMNEY = PREFIX + '_Chimney_01'
TANK = 'SM_Baltic_SiloWater_01'
CHIMNEYS = ((6857.59, 4599.67), (6849.18, 4599.67),
            (6866.6, 4599.44), (6885.16, 4624.85))
PLACEMENTS = 'd9286ae0bbcafc8c61234839ce668ec0e4fb7f40e62c00fa715d91506d4ea238'
ROOF_HEIGHT = 25.44
WALL_SPLIT = 25.85
SHAFT_TOP = 29.8
EDGE_COUNTS = (45, 47, 46, 49)
SIGNATURE = {MAIN: 1, CHIMNEY: 4, TANK: 1,
             PREFIX + '_Facade_01': 1, PREFIX + '_Facade_02': 1,
             PREFIX + '_Wall_01': 36, PREFIX + '_Wall_02': 16,
             PREFIX + '_Wall_03': 4, PREFIX + '_Wall_05': 18,
             PREFIX + '_Wall_Int_01': 27, PREFIX + '_Wall_Int_02': 33,
             'SM_Baltic_Beer_tank_01_TEMP': 5}
SIGNATURE.update({'SM_Baltic_HS_Asbestos_Roof_' + n: count for n, count in
                  [('01', 19), ('02', 71), ('03', 76), ('04', 29),
                   ('05', 49), ('06', 3), ('07', 13)]})


def _placement_digest(parts):
    rows = sorted((p['name'], tuple(round(float(x), 3) for x in p['transform']))
                  for p in parts)
    return hashlib.sha256(json.dumps(rows, separators=(',', ':')).encode()).hexdigest()


def matches(slug, parts):
    if slug != 'erangel' or Counter(p.get('name') for p in parts) != SIGNATURE:
        return False
    try:
        return _placement_digest(parts) == PLACEMENTS
    except (KeyError, TypeError, ValueError):
        return False


def _source_valid(parts, old):
    roof = old.get('roof_6')
    if roof is None or roof.shape != (244, 3, 3) or not np.isfinite(roof).all():
        return False
    if not np.allclose(roof.min((0, 1)), [6843.54, 32.04, 4596.84], atol=.08):
        return False
    if not np.allclose(roof.max((0, 1)), [6889.51, 32.36, 4636.99], atol=.08):
        return False
    for p in parts:
        if p['name'] in (MAIN, TANK, CHIMNEY):
            expected = {MAIN: 25.44, TANK: 25.83, CHIMNEY: 32.34}[p['name']]
            if abs(p['origin_height_m'] + p['local_bounds_m'][5] - expected) > .03:
                return False
    return _wall_valid(parts, old)


def _wall_valid(parts, old):
    wall = old.get('wall_5')
    if wall is None or wall.shape != (560, 3, 3) or not np.isfinite(wall).all():
        return False
    if not np.allclose(wall.min((0, 1)), [6843.4, 25.85, 4606.69], atol=.08):
        return False
    if not np.allclose(wall.max((0, 1)), [6845., 29.8, 4615.52], atol=.08):
        return False
    facade = next(p for p in parts if p['name'] == PREFIX + '_Facade_02')
    return abs(facade['origin_height_m'] + facade['local_bounds_m'][5] - 28.65) < .03


def _clip_polygon(triangle, height):
    vertices = []
    for start, end in zip(triangle, np.roll(triangle, -1, axis=0)):
        if start[1] <= height:
            vertices.append(start)
        if (start[1] < height < end[1]) or (end[1] < height < start[1]):
            vertices.append(start + (end - start) * ((height - start[1]) / (end[1] - start[1])))
    return vertices


def _clip_wall(wall, height):
    result = []
    for triangle in wall:
        points = _clip_polygon(triangle, height)
        for i in range(1, len(points) - 1):
            face = np.asarray([points[0], points[i], points[i + 1]])
            if np.linalg.norm(np.cross(face[1] - face[0], face[2] - face[0])) > 1e-7:
                result.append(face)
    return np.asarray(result, dtype='<f4').reshape(-1, 3, 3)


def _cap(part):
    if part['name'] == CHIMNEY:
        return _chimney_cap(part)
    rings = [ring for facet in part['roof_facets'] for ring in facet['outlines']]
    ring = max(rings, key=lambda r: Polygon(r).area)
    polygon = Polygon(ring)
    if polygon.buffer(0).area < .1:
        raise ValueError('invalid roof outline')
    mesh = Mesh(part)
    mesh.footprint({'outlines': [ring]}, .08, top=part['local_bounds_m'][5], role='roof')
    return mesh.faces('roof_0')


def _chimney_cap(part):
    mesh = Mesh(part)
    height = part['local_bounds_m'][5]
    angles = np.linspace(0, 2 * np.pi, 33)
    for a, b in zip(angles[:-1], angles[1:]):
        def point(angle, radius):
            return (radius * np.cos(angle), height, radius * np.sin(angle))
        outer_a, outer_b = point(a, 1.23), point(b, 1.23)
        inner_a, inner_b = point(a, 1.08), point(b, 1.08)
        mesh.triangle([outer_a, outer_b, inner_b], role='roof')
        mesh.triangle([outer_a, inner_b, inner_a], role='roof')
    return mesh.faces('roof_0')


def _shaft_edges(old):
    wall = np.asarray(old['wall_6'])
    bottom = np.isclose(wall[:, :, 1], SHAFT_TOP, atol=.01)
    wall = wall[bottom.sum(axis=1) == 2]
    edges = wall[np.isclose(wall[:, :, 1], SHAFT_TOP, atol=.01)].reshape(-1, 2, 3)
    if len(edges) != sum(EDGE_COUNTS):
        raise ValueError('unexpected chimney walls')
    return edges


def _shaft_for_part(part, edges, roof, *, count):
    center = np.asarray(part['transform'][4:])
    mid = edges[:, :, (0, 2)].mean(axis=1)
    selected = edges[np.linalg.norm(mid - center, axis=1) < 1.8]
    if len(selected) != count:
        raise ValueError('unexpected chimney footprint')
    points = np.concatenate((selected[:, :, (0, 2)].reshape(-1, 2), mid[
        np.linalg.norm(mid - center, axis=1) < 1.8]))
    if not np.allclose(heights(roof, points), ROOF_HEIGHT, atol=.02):
        raise ValueError('chimney has no roof support')
    return selected


def _shaft_faces(part, edges, *, low, high):
    mesh = Mesh(part)
    local = (edges - mesh.origin) @ np.linalg.inv(mesh.basis)
    for edge in local:
        a, b = edge
        a_low, b_low = a.copy(), b.copy()
        a_high, b_high = a.copy(), b.copy()
        a_low[1] = b_low[1] = low - mesh.origin[1]
        a_high[1] = b_high[1] = high - mesh.origin[1]
        mesh.triangle([a_low, b_low, b_high], role='wall')
        mesh.triangle([a_low, b_high, a_high], role='wall')
    return mesh.faces('wall_0')


def _add_shafts(parts, old, result, *, roof):
    edges = _shaft_edges(old)
    for part in (p for p in parts if p['name'] == CHIMNEY):
        center = tuple(part['transform'][4:])
        count = EDGE_COUNTS[CHIMNEYS.index(center)]
        selected = _shaft_for_part(part, edges, roof, count=count)
        for level, low, high in ((4, ROOF_HEIGHT, WALL_SPLIT), (5, WALL_SPLIT, SHAFT_TOP)):
            name = f'wall_{level}'
            faces = _shaft_faces(part, selected, low=low, high=high)
            result[name] = np.concatenate((result.get(name, np.empty((0, 3, 3))), faces)).astype('<f4')


def build(parts, old, field, *, group=None):
    try:
        if not matches('erangel', parts) or not _source_valid(parts, old):
            return None
        main = next(p for p in parts if p['name'] == MAIN)
        roof = _cap(main)
        caps = [_cap(p) for p in parts if p['name'] == CHIMNEY]
        tank = next(p for p in parts if p['name'] == TANK)
        result = {k: v for k, v in old.items() if k != 'roof_6'}
        result['roof_4'] = np.concatenate((result.get('roof_4', np.empty((0, 3, 3))),
                                           roof, _cap(tank))).astype('<f4')
        result['roof_6'] = np.concatenate(caps).astype('<f4')
        result['wall_5'] = _clip_wall(old['wall_5'], 28.65)
        _add_shafts(parts, old, result, roof=roof)
        return result
    except (KeyError, TypeError, ValueError, IndexError):
        return None

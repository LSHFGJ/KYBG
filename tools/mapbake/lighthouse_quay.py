"""Repair the reviewed Erangel lighthouse causeway family."""
from collections import Counter
import math

import numpy as np
from shapely.geometry import MultiPoint, Polygon, box
from shapely.ops import unary_union

from forms import prism

COUNTS = {'Baltic_DockPart2_mdl': 22, 'Baltic_SplineRoad_B_02': 12,
          'Baltic_DockPart1_mdl_under': 12, 'SM_Baltic_Concrete_Prop01_YHG_SM': 7,
          'Baltic_Box_brush08_SM': 3, 'SM_Baltic_Lighthouse_01': 1}
TOWER = 'SM_Baltic_Lighthouse_01'
ROAD = 'Baltic_SplineRoad_B_02'


def matches(slug, parts):
    if slug != 'erangel':
        return False
    try:
        if Counter(p['name'] for p in parts) != COUNTS:
            return False
        tower = next(p for p in parts if p['name'] == TOWER)
        t = tower['transform']
        if len(t) != 6 or not all(math.isfinite(v) for v in t):
            return False
        if not np.allclose(t, [0, 1, -1, 0, 2645.37, 5990.78], atol=.02, rtol=0):
            return False
        roads = sorted((p['transform'] for p in parts if p['name'] == ROAD),
                       key=lambda t: t[5])
        return all(len(t) == 6 and np.allclose(t, [0, -1, 1, 0, 2644.93,
                   5798.72 + 15.1*i], atol=.04, rtol=0) for i, t in enumerate(roads))
    except (KeyError, TypeError, ValueError, StopIteration, IndexError):
        return False


def _tower_shape(parts):
    tower = next(p for p in parts if p['name'] == TOWER)
    shape = Polygon(tower['outlines'][0])
    if not shape.is_valid or not 45 < shape.area < 100:
        raise ValueError('unexpected tower outline')
    return shape



def _source_roof(parts):
    tower = next(p for p in parts if p['name'] == TOWER)
    shapes = [Polygon(ring).buffer(0) for facet in tower['roof_facets']
              for ring in facet['outlines'] if len(ring) >= 3]
    plan = unary_union(shapes)
    if not plan.is_valid or not 20 < plan.area < 26:
        raise ValueError('unexpected source roof')
    return plan


def _join_faces(parts, walls):
    brushes = [p for p in parts if p['name'] == 'Baltic_Box_brush08_SM'
               and abs(p['transform'][5] - 5953.86) < .03]
    if len(brushes) != 1:
        raise ValueError('missing causeway support')
    brush = brushes[0]
    height = brush['vertical_bounds_m'][1]
    shape = Polygon(brush['outlines'][0])
    if abs(height - 3.71) > .02 or not shape.is_valid:
        raise ValueError('unexpected support')
    plan = shape.intersection(box(2638.6, 5979.94, 2651.3, 5984.33))
    if not 50 < plan.area < 60:
        raise ValueError('unexpected join footprint')
    west, north, east, _ = plan.bounds
    # The road ends a metre above the adjoining platform. Close the
    # exposed front below its slab without inventing stairs or a ramp.
    edge = np.array([[west, height, north], [east, height, north],
                     [east, 4.60, north], [west, 4.60, north]], dtype='<f4')
    face = edge[[[0, 1, 2], [2, 3, 0]]]
    slab = prism(plan, bottom=height-.12, top=height)
    return np.concatenate([_dedupe_sides(slab, walls), face])



def _covered_side(face, walls):
    x = face[0, 0]
    same_plane = walls[np.all(np.abs(walls[:, :, 0] - x) < .00001, axis=1)]
    polygons = [Polygon(tri[:, [2, 1]]) for tri in same_plane]
    polygons = [poly for poly in polygons if poly.is_valid and poly.area > 0]
    if not polygons:
        return False
    target = Polygon(face[:, [2, 1]])
    return target.difference(unary_union(polygons)).area < 1e-9


def _dedupe_sides(slab, walls):
    if not len(walls):
        return slab
    keep = []
    for face in slab:
        vertical = np.ptp(face[:, 0]) < .00001 and np.ptp(face[:, 1]) > .01
        if not vertical or not _covered_side(face, walls):
            keep.append(face)
    return np.asarray(keep, dtype='<f4').reshape(-1, 3, 3)

def _tower_roof(shape, faces):
    tops = [Polygon(t[:, [0, 2]]) for t in faces
            if np.all(np.abs(t[:, 1] - 20.64) < .02)]
    tops = [p for p in tops if p.is_valid and p.area > 1e-6]
    if not tops:
        raise ValueError('missing roof projection')
    plan = unary_union(tops).intersection(shape)
    if plan.is_empty or plan.area < 1:
        raise ValueError('missing tower roof')
    return prism(plan, bottom=20.32, top=20.64)


def _clip_height(triangle):
    points = []
    for a, b in zip(triangle, np.roll(triangle, -1, axis=0)):
        if a[1] <= 4.72:
            points.append(a)
        if (a[1] < 4.72 < b[1]) or (b[1] < 4.72 < a[1]):
            points.append(a + (b-a) * ((4.72-a[1]) / (b[1]-a[1])))
    return [np.array([points[0], points[i], points[i+1]])
            for i in range(1, len(points)-1)]


def _walls(shape, faces):
    result = []
    for triangle in faces:
        projection = MultiPoint(triangle[:, [0, 2]]).convex_hull
        if triangle[:, 1].max() <= 4.72 or projection.intersects(shape):
            result.append(triangle)
        else:
            result.extend(_clip_height(triangle))
    return np.asarray(result, dtype='<f4').reshape(-1, 3, 3)


def _road_faces(parts):
    shapes = []
    for part in parts:
        if part['name'] != ROAD:
            continue
        low, high = part['vertical_bounds_m']
        if abs(low - .76) > .03 or abs(high - 4.72) > .03:
            raise ValueError('unexpected road height')
        shape = Polygon(part['outlines'][0])
        if not shape.is_valid or not 180 < shape.area < 200:
            raise ValueError('unexpected road outline')
        shapes.append(shape)
    plan = unary_union(shapes)
    if plan.geom_type != 'Polygon' or not plan.is_valid:
        raise ValueError('disconnected road')
    return prism(plan, bottom=4.60, top=4.72)


def build(parts, old, field):
    if (not matches('erangel', parts) or 'roof_7' not in old
            or len(old.get('deck_0', ())) > 0):
        return None
    try:
        shape = _tower_shape(parts)
        roof = _tower_roof(_source_roof(parts), old['roof_7'])
        road = _road_faces(parts)
        walls = _walls(shape, old['wall_3']) if 'wall_3' in old else np.empty((0, 3, 3))
        join = _join_faces(parts, walls)
        if not len(road):
            return None
        result = dict(old)
        result['roof_7'] = roof.astype('<f4')
        if 'wall_3' in old:
            result['wall_3'] = walls
        result['deck_0'] = np.concatenate((road, join))
        return result
    except (KeyError, TypeError, ValueError, IndexError):
        return None

"""Remove island plates borrowed from a neighboring boat ramp's cuts."""
from collections import Counter

import numpy as np
from shapely.geometry import MultiPoint, Polygon
from shapely.ops import unary_union
from engine.walls import build_buildings
from tiled_pipeline import architecture
from tiled_pipeline.export import indexed

ISLAND = 'SM_Kiki_SeaSolarIslands_01'
RAMP = 'Kiki_BoatRamp_01'
CATWALK = 'Kiki_Baltic_Bridge_Catwalk_A'
COUNTS = {ISLAND: 3, RAMP: 1, CATWALK: 12}
ISLAND_BOUNDS = [-59.87, -52.45, -26.39, 59.87, 52.45, 1.3]
RAMP_BOUNDS = [-5, -8, -4.08, 5, 5.44, .21]
HEIGHT_TOL = .05
AREA_TOL = .08
SLAB_DEPTH = .22


def matches(slug, parts):
    if slug != 'deston' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        for part in parts:
            t = np.asarray(part['transform'], dtype=float)
            if t.shape != (6,) or not np.isfinite(t).all():
                return False
            if abs(np.linalg.det(t[:4].reshape(2, 2))) < .4:
                return False
        return True
    except (TypeError, ValueError, KeyError):
        return False


def _outline(part):
    polygons = [Polygon(ring) for ring in part['outlines']]
    if not polygons or any(not p.is_valid or p.area <= 0 for p in polygons):
        raise ValueError('invalid source outline')
    return unary_union(polygons)


def _ramp_height(ramp):
    if not np.allclose(ramp['local_bounds_m'], RAMP_BOUNDS, atol=.03, rtol=0):
        raise ValueError('unexpected ramp')
    height = float(ramp['origin_height_m']) - 2.7
    cuts = ramp['sections']
    if not any(abs(s['height_m']-height) < HEIGHT_TOL for s in cuts):
        raise ValueError('missing ramp cut')
    return height


def _island_shapes(islands, field, height):
    shapes = []
    for part in islands:
        if not np.allclose(part['local_bounds_m'], ISLAND_BOUNDS, atol=.03, rtol=0):
            raise ValueError('unexpected island')
        shape = _outline(part)
        center = shape.representative_point()
        if not 4000 < shape.area < 5000 or field.sample(center.x, center.y, raw=True) < height+1:
            raise ValueError('island surface unsupported')
        shapes.append(shape)
    if unary_union(shapes).area < sum(s.area for s in shapes)*.98:
        raise ValueError('overlapping islands')
    return shapes


def _sources(parts, field):
    ramp = next(p for p in parts if p['name'] == RAMP)
    height = _ramp_height(ramp)
    for part in parts:
        if part is not ramp and any(abs(s['height_m']-height) < .5 for s in part['sections']):
            raise ValueError('other source has a nearby cut')
    islands = [p for p in parts if p['name'] == ISLAND]
    return ramp, height, _island_shapes(islands, field, height)


def _ramp_slab(ramp, field, height):
    west, north, east, south = _outline(ramp).bounds
    bounds = [west-10, north-10, east+10, south+10]
    body = build_buildings({'instances': [ramp], 'bounds_m': bounds}, terrain_height=field.sample)
    batches, _ = architecture.batches(body, field)
    candidates = []
    for (role, _), faces in batches.items():
        if role != 'slab':
            continue
        mesh = indexed(faces)
        triangles = mesh['POSITION'][mesh['indices']].reshape(-1, 3, 3)
        if abs(float(triangles[:, :, 1].max())-height) < HEIGHT_TOL:
            candidates.append(triangles)
    if len(candidates) != 1:
        raise ValueError('ambiguous independent ramp slab')
    return candidates[0]


def _valid_top_shapes(top):
    shapes = [Polygon(t[:, (0, 2)]) for t in top]
    return [shape for shape in shapes if shape.is_valid and shape.area > 1e-8]


def _top_shape(faces, height):
    if not isinstance(faces, np.ndarray) or faces.ndim != 3 or faces.shape[1:] != (3, 3):
        raise ValueError('invalid faces')
    if not np.isfinite(faces).all() or faces.dtype != np.float32:
        raise ValueError('invalid face data')
    top = faces[(np.abs(faces[:, :, 1]-height) < .01).all(axis=1)]
    shapes = _valid_top_shapes(top)
    if not shapes:
        raise ValueError('missing top faces')
    return unary_union(shapes)


def _slab_at_height(faces, height):
    if abs(float(faces[:, :, 1].max())-height) > HEIGHT_TOL:
        raise ValueError('wrong slab height')
    slab = _top_shape(faces, height)
    if float(faces[:, :, 1].min()) < height-SLAB_DEPTH-HEIGHT_TOL:
        raise ValueError('unrelated geometry in slab')
    points = MultiPoint(faces[:, :, (0, 2)].reshape(-1, 2))
    if not slab.buffer(.03).covers(points):
        raise ValueError('unrelated geometry outside slab')
    return slab


def _candidate(old, height, shapes, *, ramp_shape):
    for key, faces in old.items():
        if not key.startswith('slab_'):
            continue
        try:
            slab = _slab_at_height(faces, height)
            expected = unary_union([*shapes, ramp_shape])
            if slab.symmetric_difference(expected).area > expected.area*AREA_TOL:
                continue
            if slab.intersection(ramp_shape).area < ramp_shape.area*.99:
                continue
            if any(slab.intersection(s).area < s.area*.9 for s in shapes):
                continue
            yield key
        except (TypeError, ValueError, IndexError):
            continue


def build(parts, old, field):
    if not matches('deston', parts) or not isinstance(old, dict):
        return None
    try:
        ramp, height, shapes = _sources(parts, field)
        faces = _ramp_slab(ramp, field, height)
        ramp_shape = _top_shape(faces, height)
        outline = _outline(ramp)
        if ramp_shape.symmetric_difference(outline).area > outline.area*AREA_TOL:
            return None
        keys = list(_candidate(old, height, shapes, ramp_shape=ramp_shape))
        if len(keys) != 1:
            return None
        return {**old, keys[0]: faces}
    except (KeyError, TypeError, ValueError, IndexError, StopIteration):
        return None

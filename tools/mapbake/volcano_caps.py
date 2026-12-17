"""Restore the verified Paramo hall's missing projected upper surface."""
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import prism

WALL_BOUNDS = [-33.17, -6.47, 5.0, .01, 6.39, 8.07]
AREA_RANGES = ((16, 18), (91, 95), (58, 61))
THICKNESS = .08
MIN_TRIANGLE_AREA = 1e-5


def _projection(wall):
    if not np.allclose(wall['local_bounds_m'], WALL_BOUNDS, atol=.02):
        return None
    facets = wall['roof_facets']
    if [len(f['outlines']) for f in facets] != [2, 1]:
        return None
    rings = [ring for facet in facets for ring in facet['outlines']]
    polys = [Polygon(ring) for ring in rings]
    if any(not p.is_valid or p.interiors or not low < p.area < high
           for p, (low, high) in zip(polys, AREA_RANGES)):
        return None
    return unary_union(polys)


def _existing(old, projection):
    polygons = []
    for name, faces in old.items():
        if not name.startswith('roof_'):
            continue
        for face in faces:
            poly = Polygon(face[:, (0, 2)])
            if poly.is_valid and poly.area > MIN_TRIANGLE_AREA and poly.intersects(projection):
                polygons.append(poly)
    return unary_union(polygons)


def add_cap(wall, old):
    try:
        projection = _projection(wall)
        top = float(wall['origin_height_m']) + WALL_BOUNDS[5]
        if projection is None or not np.isfinite(top):
            return old
        missing = projection.difference(_existing(old, projection))
        added = prism(missing, bottom=top - THICKNESS, top=top)
        if not len(added):
            return old
        roof = old.get('roof_0', np.empty((0, 3, 3), dtype='<f4'))
        return {**old, 'roof_0': np.concatenate((roof, added))}
    except (KeyError, TypeError, ValueError, IndexError):
        return old

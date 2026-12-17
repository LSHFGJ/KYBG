"""Restore exposed, missing Haven concrete plates from their source outlines."""
import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from forms import Mesh

EXTRA_NAMES = frozenset({'Heaven_ConcreteSlab_01'})
_BOUNDS = np.array([-15.05, -14.87, .05, 15.05, 14.86, .31])


def _valid_placement(part):
    bounds = np.asarray(part['local_bounds_m'], dtype=float)
    t = np.asarray(part['transform'], dtype=float)
    origin = float(part['origin_height_m'])
    vertical = np.asarray(part['vertical_bounds_m'], dtype=float)
    if (bounds.shape != (6,) or t.shape != (6,) or vertical.shape != (2,)):
        return False
    return (np.allclose(bounds, _BOUNDS, atol=.02, rtol=0) and
            np.isfinite(t).all() and np.isfinite(origin) and
            np.allclose(vertical, origin + bounds[[2, 5]], atol=.03, rtol=0) and
            .02 < abs(np.linalg.det(t[:4].reshape(2, 2))) < 4)


def _geometry(part):
    try:
        if part.get('name') not in EXTRA_NAMES or not _valid_placement(part):
            return None
        poly = unary_union([Polygon(r) for r in part['outlines']]).buffer(.00001).buffer(-.00001)
        if poly.geom_type != 'Polygon' or not poly.is_valid or poly.area < 1 or poly.interiors:
            return None
        return poly
    except (KeyError, TypeError, ValueError):
        return None


def _above_ground(poly, bottom, field):
    if field is None:
        return False
    x0, z0, x1, z1 = poly.bounds
    points = [(x, z) for x in np.linspace(x0, x1, 9)
              for z in np.linspace(z0, z1, 9) if poly.covers(Point(x, z))]
    points += list(poly.exterior.coords)
    try:
        xy = np.asarray(points)
        heights = np.asarray(field.sample(xy[:, 0], xy[:, 1], raw=False))
        return bool(np.isfinite(heights).all() and np.all(heights < bottom - .1))
    except (ValueError, TypeError, AttributeError):
        return False


def _clear(poly, heights_bounds, layers):
    bottom, top = heights_bounds
    near = []
    x0, z0, x1, z1 = poly.bounds
    for name, values in layers.items():
        if not name.startswith(('roof_', 'slab_', 'deck_', 'wall_')):
            continue
        faces = np.asarray(values)
        if not len(faces):
            continue
        heights = faces[:, :, 1].mean(axis=1)
        if name.startswith('wall_'):
            level = np.abs(heights - top) < .08
        else:
            level = (heights >= bottom - .08) & (heights <= top + .08)
        mask = ((np.ptp(faces[:, :, 1], axis=1) < .03) & level &
                (faces[:, :, 0].max(axis=1) >= x0) & (faces[:, :, 0].min(axis=1) <= x1) &
                (faces[:, :, 2].max(axis=1) >= z0) & (faces[:, :, 2].min(axis=1) <= z1))
        for face in faces[mask]:
            triangle = Polygon(face[:, [0, 2]])
            if triangle.is_valid and triangle.area > .001 and triangle.intersects(poly):
                near.append(triangle)
    return not near or unary_union(near).intersection(poly).area < poly.area * .01


def restore(part, layers, field):
    poly = _geometry(part)
    if poly is None:
        return None
    bottom, top = part['vertical_bounds_m']
    if not _above_ground(poly, bottom, field) or not _clear(poly, (bottom, top), layers):
        return None
    mesh = Mesh(part)
    mesh.footprint({'outlines': [list(poly.exterior.coords)]}, top-bottom,
                   top=top-part['origin_height_m'], role='deck')
    return {'deck_0': mesh.faces('deck_0')}

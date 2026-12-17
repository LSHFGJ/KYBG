"""Recover measured thatch panels from their individual footprints."""
from collections import Counter

import numpy as np
from shapely import constrained_delaunay_triangles
from shapely.geometry import Polygon
from shapely.ops import unary_union
from forms import Mesh

MODULE = 'SM_DES_Rural_Small_01_Roof_Module_03'
HAY = 'SM_DES_HS_RoofHay'
SIGNATURE = Counter({MODULE: 24, HAY: 2})
MIN_SURFACE_FRACTION = .9


def matches(slug, parts):
    if slug != 'sanhok' or Counter(p.get('name') for p in parts) != SIGNATURE:
        return False
    try:
        return all(np.asarray(p['transform'], dtype=float).shape == (6,) and
                   np.isfinite(np.asarray(p['transform'], dtype=float)).all() for p in parts)
    except (KeyError, TypeError, ValueError):
        return False


def _sides(parts):
    panels = [p for p in parts if p['name'] == MODULE]
    axes = np.array([p['transform'][:2] for p in panels], dtype=float)
    scales = np.linalg.norm(axes, axis=1)
    if np.any((scales < .5) | (scales > 1.2)):
        return None
    axes /= scales[:, None]
    dots = axes @ axes[0]
    if np.any(np.abs(dots) < .99):
        return None
    sides = [[p for p, d in zip(panels, dots) if d > 0],
             [p for p, d in zip(panels, dots) if d < 0]]
    return sides if all(len(side) == 12 for side in sides) else None


def _fit(side):
    axis = np.asarray(side[0]['transform'][:2], dtype=float)
    axis /= np.linalg.norm(axis)
    across = np.array([-axis[1], axis[0]])
    points = np.array([p['transform'][4:] for p in side], dtype=float)
    heights = np.array([p['origin_height_m'] for p in side], dtype=float)
    center = points.mean(axis=0)
    xy = (points-center) @ np.column_stack((axis, across))
    design = np.column_stack((xy, np.ones(len(xy))))
    coeff, _, rank, _ = np.linalg.lstsq(design, heights, rcond=None)
    if rank != 3 or not np.isfinite(coeff).all():
        return None
    if not .7 < coeff[0] < 1.4 or abs(coeff[1]) > .12 or np.max(abs(design @ coeff-heights)) > .18:
        return None
    return center, axis, across, coeff


def _polygon(part, fit):
    center, axis, across, _ = fit
    rings = part['outlines']
    if len(rings) != 1:
        return None
    coords = np.asarray(rings[0], dtype=float)
    if coords.ndim != 2 or coords.shape[1] != 2 or not np.isfinite(coords).all():
        return None
    poly = Polygon(coords)
    local = (coords-np.asarray(part['transform'][4:])) @ np.column_stack((axis, across))
    extent = np.ptp(local, axis=0)
    if not poly.is_valid or not .7 < extent[0] < 1.7 or not 2.1 < extent[1] < 3.5:
        return None
    if np.max(np.abs(local)) > 4 or not 1.5 < poly.area < 5:
        return None
    return poly


def _height(coords, fit):
    center, axis, across, coeff = fit
    xy = (coords-center) @ np.column_stack((axis, across))
    return xy @ coeff[:2] + coeff[2] + .12


def _surface(polygons, fits, field):
    points = np.array([[p.centroid.x, p.centroid.y] for p in polygons])
    expected = np.array([_height(p[None, :], fit)[0] for p, fit in zip(points, fits)])
    raw = np.asarray(field.sample(points[:, 0], points[:, 1], raw=True))
    ground = np.asarray(field.sample(points[:, 0], points[:, 1], raw=False))
    if raw.shape != expected.shape or ground.shape != expected.shape or not np.isfinite([raw, ground]).all():
        return False
    # A few two-metre cells may include vegetation or neighbouring objects.
    delta = raw - expected
    supported = np.count_nonzero(delta < 2.8) >= MIN_SURFACE_FRACTION * len(delta)
    return bool(np.all(delta > -1.) and supported and
                np.all((expected-ground > 2) & (expected-ground < 9)))


def _split_overlap(shapes, fits):
    overlap = shapes[0].intersection(shapes[1])
    if overlap.is_empty or overlap.area < 1e-8:
        return shapes
    gradient = (fits[0][1]*fits[0][3][0] + fits[0][2]*fits[0][3][1] -
                fits[1][1]*fits[1][3][0] - fits[1][2]*fits[1][3][1])
    length = np.linalg.norm(gradient)
    if length < .1:
        return None
    center = np.array([overlap.centroid.x, overlap.centroid.y])
    delta = _height(center[None, :], fits[0])[0] - _height(center[None, :], fits[1])[0]
    normal = gradient / length
    origin = center - normal * delta / length
    tangent = np.array([-normal[1], normal[0]])
    bounds = np.array(overlap.bounds)
    span = np.linalg.norm(bounds[2:]-bounds[:2]) * 4 + 10
    a, b = origin - tangent*span, origin + tangent*span
    half = Polygon([a, b, b-normal*span*2, a-normal*span*2])
    first = overlap.intersection(half)
    return [shapes[0].difference(overlap).union(first),
            shapes[1].difference(first)]


def _polygons(sides, fits):
    polygons = []
    for side, fit in zip(sides, fits):
        group = [_polygon(part, fit) for part in side]
        if any(poly is None for poly in group):
            return None
        polygons.append(group)
    return polygons


def _pieces(shape):
    if shape.geom_type == 'Polygon':
        return [shape]
    return [part for part in shape.geoms if part.geom_type == 'Polygon']


def _mesh(shapes, fits):
    mesh = Mesh({'transform': [1, 0, 0, 1, 0, 0], 'origin_height_m': 0})
    for shape, fit in zip(shapes, fits):
        triangles = [tri for poly in _pieces(shape) for tri in constrained_delaunay_triangles(poly).geoms]
        for tri in triangles:
            if tri.area < 1e-6:
                continue
            xy = np.asarray(tri.exterior.coords)[:3]
            vertices = np.column_stack((xy[:, 0], _height(xy, fit), xy[:, 1]))
            mesh.triangle(vertices, role='roof')
            mesh.triangle(vertices[::-1] - [0, .08, 0], role='roof')
    return mesh.faces('roof_0')


def _surface_groups(polygons, fits, field):
    flat = [poly for group in polygons for poly in group]
    panel_fits = [fit for group, fit in zip(polygons, fits) for _ in group]
    return _surface(flat, panel_fits, field)


def _prepare(parts, field):
    sides = _sides(parts)
    if sides is None:
        return None
    fits = [_fit(side) for side in sides]
    if any(fit is None for fit in fits):
        return None
    polygons = _polygons(sides, fits)
    if polygons is None or not _surface_groups(polygons, fits, field):
        return None
    shapes = _split_overlap([unary_union(group) for group in polygons], fits)
    return (shapes, fits) if shapes is not None else None


def build(parts, old, field):
    if not matches('sanhok', parts) or any(len(v) for v in old.values()):
        return None
    try:
        prepared = _prepare(parts, field)
        if prepared is None:
            return None
        faces = _mesh(*prepared)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        faces = faces[area >= 1e-6]
        if not len(faces):
            return None
        return {**old, 'roof_0': faces}
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

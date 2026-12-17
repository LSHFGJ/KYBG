"""Restore isolated Rondo farm frames from their source roof and post traces."""
import numpy as np
from shapely import constrained_delaunay_triangles
from shapely.geometry import Polygon
from shapely.ops import unary_union
from forms import Mesh

EXTRA_NAMES = frozenset({'SM_NE_Deco_Farm_Site_01'})
_BOUNDS = [-.02, -10.92, -2.28, 5.8, 0., 5.58]
_POSTS = [(x, z) for x in (.32, 5.44) for z in (-.6, -3.82, -7.02, -10.22)]


def _local(part, points):
    a, b, c, d, east, south = part['transform']
    return (np.asarray(points) - [east, south]) @ np.linalg.inv([[a, b], [c, d]])


def _valid(part):
    if part.get('name') not in EXTRA_NAMES:
        return False
    t = np.asarray(part['transform'], dtype=float)
    if len(t) != 6 or not np.isfinite(t).all():
        return False
    basis = t[:4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.004, rtol=0):
        return False
    if not np.allclose(part['local_bounds_m'], _BOUNDS, atol=.03, rtol=0):
        return False
    if abs(part['vertical_bounds_m'][1] - part['origin_height_m'] - 5.58) > .03:
        return False
    sections = part.get('sections', [])
    if len(sections) != 1 or not sections[0].get('segments'):
        return False
    segments = np.asarray(sections[0]['segments']).reshape(-1, 2, 2)
    centers = _local(part, segments.mean(axis=1))
    return all(np.min(np.linalg.norm(centers - post, axis=1)) < .16 for post in _POSTS)


def _roof(part):
    shapes = []
    for facet in part.get('roof_facets', []):
        shape = Polygon()
        for ring in facet['outlines']:
            polygon = Polygon(ring)
            if not polygon.is_valid:
                return None
            shape = shape.symmetric_difference(polygon)
        shapes.append(shape)
    shape = unary_union(shapes)
    if not 40 < shape.area < 65:
        return None
    return shape


def _clear(part, layers):
    a, b, c, d, east, south = part['transform']
    corners = np.array([[.25, -.3], [5.5, -.3], [.25, -10.5], [5.5, -10.5]])
    world = corners @ np.array([[a, b], [c, d]]) + [east, south]
    lower, upper = world.min(axis=0), world.max(axis=0)
    base, top = part['origin_height_m'], part['vertical_bounds_m'][1]
    for name, faces in layers.items():
        if name == 'Ground' or not len(faces):
            continue
        faces = np.asarray(faces)
        lo, hi = faces.min(axis=1), faces.max(axis=1)
        mask = ((lo[:, 0] < upper[0]) & (hi[:, 0] > lower[0]) &
                (lo[:, 2] < upper[1]) & (hi[:, 2] > lower[1]) &
                (lo[:, 1] < top) & (hi[:, 1] > base + .1))
        if not mask.any():
            continue
        local = _local(part, faces[mask][:, :, (0, 2)])
        lo, hi = local.min(axis=1), local.max(axis=1)
        if np.any((lo[:, 0] < 5.5) & (hi[:, 0] > .25) &
                  (lo[:, 1] < -.3) & (hi[:, 1] > -10.5)):
            return False
    return True


def _height_ok(part, field):
    a, b, c, d, east, south = part['transform']
    top = part['vertical_bounds_m'][1]
    for x in (1., 3., 5.):
        for z in (-2., -5., -9.):
            e, s = a*x+c*z+east, b*x+d*z+south
            raw, ground = field.sample(e, s, raw=True), field.sample(e, s, raw=False)
            if not np.isfinite([raw, ground]).all() or not top-.7 <= raw <= top+.5:
                return False
            if ground > part['origin_height_m'] + .1:
                return False
    return True


def _roof_edges(mesh, part, polygon):
    top = part['local_bounds_m'][5]
    for ring in [polygon.exterior, *polygon.interiors]:
        coords = _local(part, ring.coords)
        for p, q in zip(coords, coords[1:]):
            if np.linalg.norm(p-q) < .02:
                continue
            x, z = p; X, Z = q
            mesh.triangle([(x, top, z), (X, top, Z), (X, top-.12, Z)], role='roof')
            mesh.triangle([(x, top, z), (X, top-.12, Z), (x, top-.12, z)], role='roof')


def _roof_faces(mesh, part, shape):
    top = part['local_bounds_m'][5]
    for tri in constrained_delaunay_triangles(shape).geoms:
        points = _local(part, np.asarray(tri.exterior.coords)[:3])
        mesh.triangle([(x, top, z) for x, z in points], role='roof')
        mesh.triangle([(x, top-.12, z) for x, z in points[::-1]], role='roof')
    polygons = [shape] if shape.geom_type == 'Polygon' else shape.geoms
    for polygon in polygons:
        _roof_edges(mesh, part, polygon)


def restore(part, layers, field):
    if not _valid(part) or not _clear(part, layers) or not _height_ok(part, field):
        return None
    shape = _roof(part)
    if shape is None:
        return None
    mesh = Mesh(part)
    _roof_faces(mesh, part, shape)
    for x, z in _POSTS:
        mesh.box((x-.1, .05, z-.1), (x+.1, 5.46, z+.1))
    result = {role: mesh.faces(role) for role in ('roof_0', 'wall_0')}
    for role, faces in result.items():
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        result[role] = faces[area > 1e-7]
    return result

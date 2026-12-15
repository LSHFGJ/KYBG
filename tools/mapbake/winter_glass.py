"""Restore only authored roof facet projections in two reviewed Vikendi groups."""
from collections import Counter

import numpy as np
from shapely import constrained_delaunay_triangles
from shapely.geometry import Polygon
from shapely.ops import unary_union

from engine.meshkit import polygons
from forms import Mesh

ROOF = 'greenhouse_roofB_v0'
COUNTS = {'greenhouse_Hbeam_v0': 24, 'greenhouse_roof_v0': 14,
          'greenhouse_gardenC_v0': 10, ROOF: 10, 'greenhouse_roofdecoB_v0': 8,
          'greenhouse_roofdeco_v0': 5, 'greenhouse_gardenB_v0': 4,
          'greenhouse_wallB_v0': 4, 'SM_DO_Fountain_02': 2,
          'greenhouse_entrance_v0': 1, 'greenhouse_floor_v0': 1,
          'greenhouse_gardenA_v0': 1, 'greenhouse_wall_v0': 1}
ANCHORS = ((1825.92, 3452.64), (1926.04, 3473.55))
# Measured ranges and sums of transforms, with positions relative to the anchor.
EXTENTS = (((1800.71, 3424.63), (1855.12, 3487.57)),
           ((1903.99, 3436.84), (1949.26, 3514.16)))
SUMS = ((-4.07, -17.0488, 16.9488, -4.2432, 224.48, 262.33),
        (-7.9218, 15.2697, -15.3215, -7.7286, 15.90, -303.62))
TOLERANCE = .02
BOUNDS = np.array([-18.05, -5.89, -11.56, -.01, 5.86, -.37])


def _rigid(transform):
    matrix = np.asarray(transform[:4]).reshape(2, 2)
    return np.allclose(matrix @ matrix.T, np.eye(2), atol=.003, rtol=0) and np.linalg.det(matrix) > .997


def _placements(parts, index):
    try:
        transforms = np.asarray([p['transform'] for p in parts], dtype=float)
    except (KeyError, TypeError, ValueError):
        return False
    if transforms.shape != (len(parts), 6) or not np.isfinite(transforms).all():
        return False
    locations = transforms[:, 4:]
    extent = np.array([locations.min(axis=0), locations.max(axis=0)])
    relative = transforms.copy()
    relative[:, 4:] -= ANCHORS[index]
    return (np.allclose(extent, EXTENTS[index], atol=TOLERANCE, rtol=0) and
            np.allclose(relative.sum(axis=0), SUMS[index], atol=TOLERANCE, rtol=0) and
            all(_rigid(p['transform']) for p in parts if p['name'] == ROOF))


def matches(slug, parts):
    if slug != 'vikendi':
        return False
    names = Counter(p.get('name') for p in parts)
    index = names.get('SM_DO_Pteranodon', 0)
    if index not in (0, 1):
        return False
    expected = Counter(COUNTS)
    if index:
        expected['SM_DO_Pteranodon'] = 1
    return names == expected and _placements(parts, index)


def _facets(part):
    result = []
    for facet in part['roof_facets']:
        shape = Polygon()
        for ring in facet['outlines']:
            if len(ring) >= 4 and ring[0] == ring[-1]:
                shape = shape.symmetric_difference(Polygon(ring).buffer(0))
        result.append(shape)
    return unary_union(result).buffer(0)


def _covered(old, bounds):
    x, z, X, Z = bounds
    shapes = []
    for name, faces in old.items():
        if not name.startswith('roof_'):
            continue
        mask = ((faces[:, :, 0].max(axis=1) >= x) & (faces[:, :, 0].min(axis=1) <= X)
                & (faces[:, :, 2].max(axis=1) >= z) & (faces[:, :, 2].min(axis=1) <= Z))
        for triangle in faces[mask]:
            poly = Polygon(triangle[:, [0, 2]])
            if poly.area > 1e-7:
                shapes.append(poly)
    return unary_union(shapes)


def _roof_part(part):
    return (np.allclose(part['local_bounds_m'], BOUNDS, atol=.02, rtol=0) and
            _rigid(part['transform']) and 69.85 <= part['origin_height_m'] <= 70.03)


def _triangle(mesh, tri, inverse, *, height):
    coords = list(tri.exterior.coords)[:3]
    world = np.array([(x, height, z) for x, z in coords])
    if np.cross(world[1]-world[0], world[2]-world[0])[1] < 0:
        world = world[::-1]
    mesh.triangle((world - mesh.origin) @ inverse, role='roof')


def _add(part, old):
    if not _roof_part(part):
        return None
    shape = _facets(part)
    if shape.is_empty or not 8.0 < shape.area < 9.5:
        return None
    shape = shape.difference(_covered(old, shape.bounds))
    mesh = Mesh(part)
    inverse = np.linalg.inv(mesh.basis)
    height = part['vertical_bounds_m'][1]
    for poly in polygons(shape):
        for tri in polygons(constrained_delaunay_triangles(poly)):
            _triangle(mesh, tri, inverse, height=height)
    return mesh.faces('roof_0')


def build(parts, old, field):
    if not matches('vikendi', parts) or not old:
        return None
    added = []
    for part in parts:
        if part['name'] == ROOF:
            faces = _add(part, old)
            if faces is None:
                return None
            added.append(faces)
    faces = np.concatenate(added)
    if not len(faces):
        return None
    cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
    faces = faces[np.linalg.norm(cross, axis=1) > 0]
    if not len(faces):
        return None
    result = dict(old)
    result['roof_0'] = np.concatenate([old.get('roof_0', np.empty((0, 3, 3), dtype='<f4')), faces])
    return result

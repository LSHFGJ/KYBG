"""Add a thin, projection-constrained cap to the surveyed Vikendi field tent."""
from collections import Counter

import numpy as np
import shapely
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from forms import Mesh

TENT = 'SM_VK_L_Tent_White'
FLOOR = 'SM_VK_HS_ItemSpot_Floor_01'
RACK = 'SM_DO_Rack_01'
COUNTS = Counter({TENT: 1, FLOOR: 1, RACK: 2})
BOUNDS = [-4.74, -5., .02, 4.74, 5.01, 5.14]
CAP_TOP = 5.14
CAP_THICKNESS = .06
INTERIOR = box(-4.55, -4.85, 4.55, 4.85)


def _basis(tent):
    t = np.asarray(tent['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return None
    basis = t[:4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.005) or np.linalg.det(basis) < .99:
        return None
    return t, basis


def _floor_placement(parts, reference):
    t, basis = reference
    floor = next(p for p in parts if p['name'] == FLOOR)
    ft = np.asarray(floor['transform'], dtype=float)
    if ft.shape != (6,) or not np.isfinite(ft).all():
        return False
    if np.linalg.norm(ft[4:] - t[4:]) > .1:
        return False
    if not np.allclose(ft[:4].reshape(2, 2) @ basis.T, np.diag([1.6, 1.7]), atol=.01):
        return False
    return True


def _rack_placement(parts, t):
    racks = [np.asarray(p['transform'], dtype=float) for p in parts if p['name'] == RACK]
    if any(r.shape != (6,) or not np.isfinite(r).all() for r in racks):
        return False
    return (np.allclose(racks[0], racks[1], atol=.02)
            and 4.5 < np.linalg.norm(racks[0][4:]-t[4:]) < 7
            and np.allclose(racks[0][:4].reshape(2, 2) @ racks[0][:4].reshape(2, 2).T,
                            np.eye(2)*.36, atol=.01))


def _placement(parts):
    reference = _basis(next(p for p in parts if p['name'] == TENT))
    return reference is not None and _floor_placement(parts, reference) and _rack_placement(parts, reference[0])


def matches(slug, parts):
    if slug != 'vikendi' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        return _placement(parts)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _source(body):
    t = np.asarray(body['transform'], dtype=float)
    inverse = np.linalg.inv(t[:4].reshape(2, 2))
    polygons = []
    for facet in body['roof_facets']:
        for ring in facet['outlines']:
            points = (np.asarray(ring, dtype=float) - t[4:]) @ inverse
            polygon = shapely.make_valid(Polygon(points))
            if not polygon.is_empty:
                polygons.append(polygon)
    if not polygons:
        return None
    region = unary_union(polygons).intersection(INTERIOR)
    return region if 40 < region.area < 90 else None


def _existing(old, mesh):
    inverse = np.linalg.inv(mesh.basis[np.ix_([0, 2], [0, 2])])
    polygons = []
    for faces in old.values():
        values = np.asarray(faces, dtype=float).reshape(-1, 3, 3)
        values = values[values[:, :, 1].max(axis=1) >= mesh.origin[1] + CAP_TOP - .2]
        local = (values[:, :, (0, 2)] - mesh.origin[[0, 2]]) @ inverse
        polygons.extend(p for tri in local if (p := Polygon(tri)).is_valid and p.area > 1e-6)
    return unary_union(polygons).buffer(.02)


def _dsm(mesh, field):
    points = mesh.world([(x, CAP_TOP, z) for x, z in ((0, 0), (-2, -2), (-2, 2), (2, -2), (2, 2))])
    values = [field.sample(e, s, raw=True) - y for e, y, s in points]
    return np.isfinite(values).all() and np.max(np.abs(values)) < .35


def _heights(parts, body):
    base = body['origin_height_m']
    floor = next(p for p in parts if p['name'] == FLOOR)
    racks = sorted(p['origin_height_m'] - base for p in parts if p['name'] == RACK)
    return (np.isfinite(base) and np.isfinite(floor['origin_height_m'])
            and abs(floor['origin_height_m'] - base + .11) < .05
            and np.allclose(racks, [.10, 1.35], atol=.05, rtol=0))


def _cap(mesh, region):
    for tri in shapely.constrained_delaunay_triangles(region).geoms:
        if tri.area < 1e-5:
            continue
        coords = list(tri.exterior.coords)[:3]
        if tri.exterior.is_ccw:
            coords.reverse()
        mesh.triangle([(x, CAP_TOP, z) for x, z in coords], role='roof')
        mesh.triangle([(x, CAP_TOP-CAP_THICKNESS, z) for x, z in coords[::-1]], role='roof')
    faces = mesh.faces('roof_0')
    normal = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
    return faces[normal > 1e-6]


def _build(parts, old, field):
    body = next(p for p in parts if p['name'] == TENT)
    if not _heights(parts, body):
        return None
    if not np.allclose(body['local_bounds_m'], BOUNDS, atol=.03, rtol=0):
        return None
    expected = [body['origin_height_m']+.02, body['origin_height_m']+CAP_TOP]
    if not np.allclose(body['vertical_bounds_m'], expected, atol=.03):
        return None
    mesh = Mesh(body)
    region = _source(body)
    if region is None or not _dsm(mesh, field):
        return None
    region = region.difference(_existing(old, mesh))
    if region.area < 40:
        return None
    faces = _cap(mesh, region)
    return {**old, 'roof_0': faces} if len(faces) else None


def build(parts, old, field):
    if not matches('vikendi', parts) or any(k.startswith('roof_') and len(v) for k, v in old.items()):
        return None
    try:
        return _build(parts, old, field)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

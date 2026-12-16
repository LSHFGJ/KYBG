"""Repair surveyed Baltic shed slabs and recover missing roof surfaces."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import triangulate, unary_union

from forms import Mesh
from industrial_halls import SMALL, METAL, SHEETS, _original_structure
from pitched import _clip

BORDER = 'Baltic_SM_Roof_Bordur_02'
EX_ROOF = 'Baltic_Ex_Roof01'
BASE = Counter({SMALL: 1, METAL: 12, SHEETS[0]: 3, SHEETS[1]: 25, SHEETS[2]: 45})
SITES = (((2959.20, 5041.64), Counter({BORDER: 5})),
         ((5610.67, 1757.19), Counter({EX_ROOF: 1})),
         ((6725.88, 5150.51), Counter({BORDER: 3})))
BOUNDS = [-15.64, -10.18, -1.57, 16.76, 10.23, 11.09]
HALF_DEPTH = 9.75


def matches(slug, parts):
    if slug != 'erangel':
        return False
    counts = Counter(p['name'] for p in parts)
    bodies = [p for p in parts if p['name'] == SMALL]
    if len(bodies) != 1:
        return False
    transform = np.asarray(bodies[0]['transform'], dtype=float)
    if transform.shape != (6,) or not np.isfinite(transform).all():
        return False
    return any(counts == BASE + extra and np.linalg.norm(transform[4:] - site) < .1
               for site, extra in SITES)


def _same_faces(a, b):
    return Counter(face.tobytes() for face in a) == Counter(face.tobytes() for face in b)


def _supported(body, slab):
    sections = body.get('sections', [])
    if len(sections) != 1 or not np.allclose(body['local_bounds_m'], BOUNDS, atol=.05):
        return False
    if slab.shape != (28, 3, 3) or not np.isfinite(slab).all():
        return False
    floor = sections[0]['height_m']
    return abs(float(slab[:, :, 1].max()) - floor - 5.45) < .03


def _sheet_extent_supported(points):
    x, z = points[:, 0], points[:, 2]
    return (-15.7 <= x.min() <= -14 and 15 <= x.max() <= 16.8
            and z.min() <= -9 and z.max() >= 9 and np.max(abs(z)) <= HALF_DEPTH)


def _profile(parts, mesh):
    inverse = np.linalg.inv(mesh.basis)
    points = []
    for part in parts:
        if part['name'] in SHEETS:
            pos = [part['transform'][4], part['origin_height_m'], part['transform'][5]]
            points.append((np.asarray(pos) - mesh.origin) @ inverse)
    points = np.asarray(points)
    if points.shape != (73, 3) or not np.isfinite(points).all():
        return None
    slope, peak = np.polyfit(abs(points[:, 2]), points[:, 1], 1)
    residual = abs(points[:, 1] - (peak + slope * abs(points[:, 2])))
    if not (-.51 < slope < -.46 and 11.0 < peak < 11.2 and residual.max() < .2):
        return None
    if not _sheet_extent_supported(points):
        return None
    return slope, peak


def _roof_coverage(old, mesh):
    inverse = np.linalg.inv(mesh.basis)
    polygons = []
    for name, faces in old.items():
        if not name.startswith('roof_'):
            continue
        for face in (faces - mesh.origin) @ inverse:
            polygon = Polygon(face[:, (0, 2)])
            if polygon.is_valid and polygon.area > 1e-7:
                polygons.append(polygon)
    return unary_union(polygons)


def _roof_faces(region, mesh, *, slope, peak):
    faces = []
    for tri in triangulate(region):
        if not region.covers(tri) or tri.area < 1e-6:
            continue
        xz = np.asarray(tri.exterior.coords)[:3]
        local = np.column_stack((xz[:, 0], peak + slope * abs(xz[:, 1]), xz[:, 1]))
        face = mesh.world(local)
        if np.cross(face[1] - face[0], face[2] - face[0])[1] < 0:
            face = face[::-1]
        faces.append(face)
    return np.asarray(faces, dtype='<f4').reshape(-1, 3, 3)


def _add_roof(parts, old, body):
    mesh = Mesh(body)
    profile = _profile(parts, mesh)
    if profile is None:
        return old
    covered = _roof_coverage(old, mesh)
    left, _, _, right, _, _ = body['local_bounds_m']
    halves = [box(left, body['local_bounds_m'][1], right, 0),
              box(left, 0, right, body['local_bounds_m'][4])]
    missing = [half.difference(covered) for half in halves]
    if sum(region.area for region in missing) < .05:
        return old
    slope, peak = profile
    added = [_roof_faces(region, mesh, slope=slope, peak=peak) for region in missing]
    added = np.concatenate(added)
    if not len(added):
        return old
    result = dict(old)
    result['roof_0'] = np.concatenate((old.get('roof_0', added[:0]), added))
    return result


def _separate(faces, source):
    counts = Counter(face.tobytes() for face in source)
    extra = []
    for face in faces:
        key = face.tobytes()
        if counts[key]:
            counts[key] -= 1
        else:
            extra.append(face)
    if any(counts.values()):
        return None
    return np.asarray(extra, dtype='<f4').reshape(-1, 3, 3)


def _clip_walls(source, mesh, profile):
    local = (source - mesh.origin) @ np.linalg.inv(mesh.basis)
    bounds = np.asarray(BOUNDS)
    if (len(local) != 576 or local[:, :, 0].min() < bounds[0] - .05
            or local[:, :, 0].max() > bounds[3] + .05
            or local[:, :, 2].min() < bounds[1] - .05
            or local[:, :, 2].max() > bounds[4] + .05):
        return None
    slope, peak = profile
    distance = peak + slope * abs(local[:, :, 2]) - local[:, :, 1]
    safe = source[(distance >= -1e-5).all(axis=1)]
    affected = local[~(distance >= -1e-5).all(axis=1)]
    pieces = [safe]
    for side in (-1, 1):
        half = _clip(affected, side * affected[:, :, 2])
        clipped = _clip(half, peak + slope * side * half[:, :, 2] - half[:, :, 1])
        pieces.append(mesh.world(clipped))
    result = np.concatenate(pieces).astype('<f4')
    normal = np.cross(result[:, 1] - result[:, 0], result[:, 2] - result[:, 0])
    return result[np.linalg.norm(normal, axis=1) > 1e-6]


def _flat_roof_is_shed(old, structure, mesh):
    roof = old.get('roof_1')
    if roof is None or len(roof) != 10 or not _same_faces(roof, structure.get('roof_1', ())):
        return False
    local = (roof - mesh.origin) @ np.linalg.inv(mesh.basis)
    return (np.allclose(local.min(axis=(0, 1)), [-15.64, 10.79, -10.18], atol=.06)
            and np.allclose(local.max(axis=(0, 1)), [16.76, 11.11, 10.23], atol=.06))


def _ex_roof_faces(part):
    facets = part.get('roof_facets', [])
    bounds = part.get('vertical_bounds_m', [])
    if len(facets) != 1 or len(bounds) != 2:
        return None
    rings = facets[0].get('outlines', [])
    if len(rings) != 1 or not np.allclose(bounds, [135.11, 139.71], atol=.03):
        return None
    poly = Polygon(rings[0])
    if not poly.is_valid or not 27.8 < poly.area < 28.2:
        return None
    faces = []
    for tri in triangulate(poly):
        if poly.covers(tri):
            xz = np.asarray(tri.exterior.coords)[:3]
            face = np.column_stack((xz[:, 0], np.full(3, bounds[1]), xz[:, 1]))
            if np.cross(face[1] - face[0], face[2] - face[0])[1] < 0:
                face = face[::-1]
            faces.append(face)
    return np.asarray(faces, dtype='<f4').reshape(-1, 3, 3)


def _cone_bounds_supported(part, faces):
    mesh = Mesh(part)
    local = (faces - mesh.origin) @ np.linalg.inv(mesh.basis)
    return (np.allclose(local.min((0, 1)), [-3.53, -1.4, -2.04], atol=.05)
            and np.allclose(local.max((0, 1)), [3.53, 10.26, 2.04], atol=.05))


def _remove_ex_cone(parts, old, structure):
    part = next(p for p in parts if p['name'] == EX_ROOF)
    if not np.allclose(part['transform'], [.999, -.035, .035, .999, 5623.96, 1768.45], atol=.01):
        return None
    faces = structure.get('roof_0', ())
    if len(faces) != 6 or 'roof_0' not in old or not _cone_bounds_supported(part, faces):
        return None
    extra = _separate(old['roof_0'], faces)
    cap = _ex_roof_faces(part)
    if extra is None or cap is None or len(cap) != 2:
        return None
    return dict(old, roof_0=extra), cap


def _repair_roof_and_walls(parts, old, body, *, structure):
    mesh = Mesh(body)
    profile = _profile(parts, mesh)
    walls = structure.get('wall_1')
    if profile is None or walls is None or 'wall_1' not in old:
        return _add_roof(parts, old, body)
    extra = _separate(old['wall_1'], walls)
    clipped = _clip_walls(walls, mesh, profile)
    if extra is None or clipped is None:
        return old
    result = dict(old, wall_1=np.concatenate((clipped, extra)))
    if np.linalg.norm(mesh.origin[[0, 2]] - SITES[2][0]) < .1:
        if not _flat_roof_is_shed(old, structure, mesh):
            return old
        result.pop('roof_1')
    return _repair_ex_roof(parts, result, body, structure=structure)


def _repair_ex_roof(parts, old, body, *, structure):
    if not any(p['name'] == EX_ROOF for p in parts):
        return _add_roof(parts, old, body)
    extracted = _remove_ex_cone(parts, old, structure)
    if extracted is None:
        return old
    without_cone, cap = extracted
    result = _add_roof(parts, without_cone, body)
    result['roof_0'] = np.concatenate((result.get('roof_0', cap[:0]), cap))
    return result


def build(parts, old, field, *, group):
    if not matches('erangel', parts) or group.get('doors') or group.get('details'):
        return None
    body = _shed_body(parts)
    slab = old.get('slab_1')
    if slab is None or not _supported(body, slab):
        return None
    structure = _original_structure(group, field)
    generated = structure.get('slab_1', ())
    if not _same_faces(slab, generated):
        return None
    result = {name: faces for name, faces in old.items() if name != 'slab_1'}
    return _repair_roof_and_walls(parts, result, body, structure=structure)


def _shed_body(parts):
    return next(p for p in parts if p['name'] == SMALL)

"""Conservatively restore the surveyed Vikendi coal warehouse roof."""
from collections import Counter

import numpy as np
import shapely
from forms import Mesh
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

BODY = 'VK_CoalMine_Warehouse_01'
ROOF = BODY + '_Roof'
COUNTS = Counter({BODY: 1, ROOF: 13, 'Metall_Barrel': 1,
                  'SM_DO_CoveredWoodStack': 4})
ROOF_POSITIONS = [(-11.3, -10.4), (-11.2, -10.4), (14.1, 18.5),
                  (5.6, 18.5), (-3.9, 18.5), (-12.8, 18.5),
                  (-15.6, -17.4), (-15.6, -8.7), (-15.6, 0),
                  (9.0, -10.4), (9.0, -17.3), (9.1, -5.0), (14.1, -.2)]
BOUNDS = [-17.28, -21.49, -3.88, 18.13, 19.58, 10.4]
CELL = 2.0


def _frame(part):
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return None
    basis = t[:4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.005) or np.linalg.det(basis) < .99:
        return None
    return t, basis


def _positions(parts, frame):
    t, basis = frame
    remaining = list(ROOF_POSITIONS)
    for part in (p for p in parts if p['name'] == ROOF):
        other = np.asarray(part['transform'], dtype=float)
        if other.shape != (6,) or not np.isfinite(other).all():
            return False
        point = (other[4:] - t[4:]) @ np.linalg.inv(basis)
        distances = np.linalg.norm(np.asarray(remaining) - point, axis=1)
        index = int(np.argmin(distances))
        if distances[index] > .3:
            return False
        remaining.pop(index)
    return not remaining


def matches(slug, parts):
    if slug != 'vikendi' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        body = next(p for p in parts if p['name'] == BODY)
        frame = _frame(body)
        return frame is not None and _positions(parts, frame)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _footprint(body):
    facets = body['roof_facets']
    rings = facets[2]['outlines']
    shapes = [Polygon(r).buffer(0) for r in rings if len(r) >= 3]
    shapes.sort(key=lambda p: p.area, reverse=True)
    if len(shapes) < 2 or not 1200 < shapes[0].area < 1260:
        return None
    if not all(p.is_valid for p in shapes):
        return None
    t, basis = _frame(body)
    coordinates = np.asarray(shapes[0].exterior.coords)
    local = (coordinates - t[4:]) @ np.linalg.inv(basis)
    bounds = [*local.min(axis=0), *local.max(axis=0)]
    if not np.allclose(bounds, [BOUNDS[0], BOUNDS[1], BOUNDS[3], BOUNDS[4]], atol=.25):
        return None
    # Smaller rings can represent openings; never cover them, including overlaps.
    return shapes[0].difference(unary_union(shapes[1:])).buffer(-.05)


def _existing(old):
    faces = [v for k, v in old.items() if k.startswith('roof_') and len(v)]
    if not faces:
        return Polygon()
    triangles = np.concatenate(faces)[:, :, (0, 2)]
    return unary_union([Polygon(t) for t in triangles if Polygon(t).area > 1e-6])


def _cell_confirmed(field, cell, height):
    x0, z0, x1, z1 = cell.bounds
    points = np.array([(x0+.2,z0+.2), (x1-.2,z0+.2), (x0+.2,z1-.2),
                       (x1-.2,z1-.2), ((x0+x1)/2,(z0+z1)/2)])
    raw = np.asarray(field.sample(points[:, 0], points[:, 1], raw=True))
    ground = np.asarray(field.sample(points[:, 0], points[:, 1], raw=False))
    return bool(np.isfinite(raw).all() and np.isfinite(ground).all()
                and np.all(abs(raw-height) < .5) and np.all(ground < height-2))


def _confirmed_region(area, field, height):
    x0, z0, x1, z1 = area.bounds
    cells = []
    for x in np.arange(np.floor(x0/CELL)*CELL, x1, CELL):
        for z in np.arange(np.floor(z0/CELL)*CELL, z1, CELL):
            cell = box(x, z, x+CELL, z+CELL)
            if area.intersects(cell) and _cell_confirmed(field, cell, height):
                cells.append(cell)
    return area.intersection(unary_union(cells))


def _triangles(body, area, height):
    mesh = Mesh(body)
    inverse = np.linalg.inv(mesh.basis)
    for tri in shapely.constrained_delaunay_triangles(area).geoms:
        if tri.area < 1e-6:
            continue
        coords = list(tri.exterior.coords)[:3]
        if tri.exterior.is_ccw:
            coords.reverse()
        points = np.array([(x, height, z) for x, z in coords])
        mesh.triangle((points - mesh.origin) @ inverse, role='roof')
    faces = mesh.faces('roof_0')
    normals = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
    return faces[np.linalg.norm(normals, axis=1) > 1e-6]


def _build(body, old, field):
    if not np.allclose(body['local_bounds_m'], BOUNDS, atol=.03, rtol=0):
        return None
    area = _footprint(body)
    if area is None or area.is_empty:
        return None
    existing = _existing(old)
    if area.intersection(existing).area > area.area * .3:
        return None
    height = float(body['origin_height_m']) + BOUNDS[-1]
    area = _confirmed_region(area.difference(existing.buffer(.02)), field, height)
    if area.is_empty or area.area < 10:
        return None
    faces = _triangles(body, area, height)
    if not len(faces):
        return None
    result = dict(old)
    result['roof_0'] = np.concatenate((old.get('roof_0', faces[:0]), faces))
    return result


def build(parts, old, field):
    if not matches('vikendi', parts) or field is None:
        return None
    try:
        body = next(p for p in parts if p['name'] == BODY)
        return _build(body, old, field)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

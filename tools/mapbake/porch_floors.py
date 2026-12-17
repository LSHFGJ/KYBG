"""Trim a generated upper floor that extends over the Rural 03 porch."""
from collections import Counter

import numpy as np
from forms import Mesh
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union

NAMES = Counter({'Kiki_Rural_03': 1, 'Kiki_Bathroom_Shower_01': 1})
PORCH_EDGE = 9.34
SHOWER_OFFSET = np.array([-0.62, 3.53])


def matches(slug, parts):
    names = Counter(p.get('name') for p in parts)
    if slug != 'deston' or names not in (NAMES, Counter({'Kiki_Rural_03': 1})):
        return False
    house = _part(parts, 'Kiki_Rural_03')
    shower = _part(parts, 'Kiki_Bathroom_Shower_01')
    try:
        a = np.asarray(house['transform'], dtype=float)
        if a.shape != (6,) or not np.isfinite(a).all():
            return False
        basis = a[:4].reshape(2, 2)
        if not np.allclose(basis @ basis.T, np.eye(2), atol=0.005, rtol=0):
            return False
        if shower is None:
            return True
        return _shower_matches(shower, a, basis)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _part(parts, name):
    return next((p for p in parts if p['name'] == name), None)


def _shower_matches(shower, house_transform, basis):
    transform = np.asarray(shower['transform'], dtype=float)
    if transform.shape != (6,) or not np.isfinite(transform).all():
        return False
    offset = (transform[4:] - house_transform[4:]) @ np.linalg.inv(basis)
    return (np.allclose(transform[:4], -house_transform[:4], atol=0.003, rtol=0)
            and np.allclose(offset, SHOWER_OFFSET, atol=0.05, rtol=0))


def _clip(vertices, edge):
    result = []
    previous = vertices[-1]
    for current in vertices:
        inside, was_inside = current[2] <= edge, previous[2] <= edge
        if inside != was_inside:
            fraction = (edge - previous[2]) / (current[2] - previous[2])
            result.append(previous + fraction * (current - previous))
        if inside:
            result.append(current)
        previous = current
    return result


FLOOR_RANGES = ((0.33, 0.55), (4.33, 4.55), (7.78, 8.00))
HEIGHT_TOLERANCE = 0.035


def _valid_slab(triangles):
    return (isinstance(triangles, np.ndarray) and triangles.ndim == 3
            and triangles.shape[1:] == (3, 3) and len(triangles) > 0
            and np.isfinite(triangles).all())


def _classify(old, origin_height, single=False):
    floors = []
    for key, triangles in old.items():
        if not key.startswith('slab_'):
            continue
        if not _valid_slab(triangles):
            return None
        heights = triangles[:, :, 1]
        floors.append((key, np.array([heights.min(), heights.max()]) - origin_height))
    if len(floors) != len(FLOOR_RANGES):
        return None
    floors.sort(key=lambda item: item[1][0])
    ranges = ((0.28, 0.50), *FLOOR_RANGES[1:]) if single else FLOOR_RANGES
    if any(not np.allclose(pair, expected, atol=HEIGHT_TOLERANCE, rtol=0)
           for (_, pair), expected in zip(floors, ranges)):
        return None
    return floors[-1][0]


def _top_polygons(top_faces):
    polygons = [Polygon(face[:, [0, 2]]) for face in top_faces]
    return [poly for poly in polygons if poly.is_valid and poly.area > 1e-9]


def _cut_intervals(local, top, edge):
    top_faces = local[np.all(np.abs(local[:, :, 1] - top) < 0.001, axis=1)]
    polygons = _top_polygons(top_faces)
    if not polygons:
        return None
    shape = unary_union(polygons)
    low, _, high, _ = shape.bounds
    cross = shape.intersection(LineString([(low - 1, edge), (high + 1, edge)]))
    segments = [cross] if cross.geom_type == 'LineString' else list(getattr(cross, 'geoms', []))
    intervals = [(line.bounds[0], line.bounds[2]) for line in segments
                 if line.geom_type == 'LineString' and line.length > 0.001]
    return intervals or None


def _cut(mesh, triangles, edge):
    local = (triangles - mesh.origin) @ np.linalg.inv(mesh.basis)
    bottom, top = local[:, :, 1].min(), local[:, :, 1].max()
    if not np.all((np.abs(local[:, :, 1] - bottom) < .001)
                  | (np.abs(local[:, :, 1] - top) < .001)):
        return None
    intervals = _cut_intervals(local, top, edge)
    if not intervals or local[:, :, 2].max() <= edge:
        return None
    for triangle in local:
        poly = _clip(triangle, edge)
        for i in range(1, len(poly) - 1):
            mesh.triangle([poly[0], poly[i], poly[i + 1]], role='slab')
    for low, high in intervals:
        a, b = [low, bottom, edge], [high, bottom, edge]
        c, d = [high, top, edge], [low, top, edge]
        mesh.triangle([a, b, c], role='slab')
        mesh.triangle([a, c, d], role='slab')
    output = mesh.faces('slab_0')
    area = np.linalg.norm(np.cross(output[:, 1] - output[:, 0],
                                   output[:, 2] - output[:, 0]), axis=1)
    cap_count = 2 * len(intervals)
    if np.any(area[-cap_count:] <= 0):
        return None
    output = output[area > 0]
    return output if len(output) > cap_count else None


ROOF_EDGE = 9.84


def _layer(old, prefix, bounds):
    found = []
    for key, triangles in old.items():
        if not key.startswith(prefix) or not _valid_slab(triangles):
            continue
        y = triangles[:, :, 1]
        if np.allclose([y.min(), y.max()], bounds,
                       atol=HEIGHT_TOLERANCE, rtol=0):
            found.append(key)
    return found[0] if len(found) == 1 else None


def _wall(mesh, triangles):
    local = (triangles - mesh.origin) @ np.linalg.inv(mesh.basis)
    for triangle in local:
        poly = _clip(triangle, PORCH_EDGE)
        for i in range(1, len(poly) - 1):
            mesh.triangle([poly[0], poly[i], poly[i + 1]], role='wall')
    output = mesh.faces('wall_0')
    if not len(output):
        return None
    area = np.linalg.norm(np.cross(output[:, 1] - output[:, 0],
                                   output[:, 2] - output[:, 0]), axis=1)
    output = output[area > 0]
    return output if len(output) else None


def _upper(parts, old, height):
    wall = _layer(old, 'wall_', (height + 8.0, height + 12.85))
    roof = _layer(old, 'roof_', (height + 12.55, height + 12.87))
    if wall is None or roof is None:
        return None
    house = _part(parts, 'Kiki_Rural_03')
    wall_faces = _wall(Mesh(house), old[wall])
    roof_faces = _cut(Mesh(house), old[roof], ROOF_EDGE)
    if wall_faces is None or roof_faces is None:
        return None
    return {wall: wall_faces, roof: roof_faces}


def build(parts, old, field):
    if not matches('deston', parts):
        return None
    house = next(p for p in parts if p['name'] == 'Kiki_Rural_03')
    height = house.get('origin_height_m')
    if not isinstance(height, (float, int)) or not np.isfinite(height):
        return None
    key = _classify(old, height, len(parts) == 1)
    if key is None:
        return None
    upper = _upper(parts, old, height)
    if upper is None:
        return None
    output = _cut(Mesh(house), old[key], PORCH_EDGE)
    if output is None:
        return None
    result = dict(old)
    result[key] = output
    result.update(upper)
    return result

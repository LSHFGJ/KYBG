"""Fill the missing main roof of a verified Vikendi warehouse family."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from forms import Mesh

WAREHOUSE = 'SM_VK_HS_Warehouse_01_UPDATED'
SHEETS = {f'SM_Baltic_Roof_Sheet_{i:02d}': n
          for i, n in ((1, 12), (2, 6), (3, 17))}
COUNTS = Counter({WAREHOUSE: 1, **SHEETS})
BOUNDS = [-23.91, -16.33, -2, 23.91, 15.8, 12.62]
OUTLINE = [(-17.14, -9.6), (-17.14, -5.4), (-23.91, -5.4),
           (-23.91, 2), (-17.14, 2), (-17.14, 8.4), (-5.01, 8.4),
           (-5.01, 15.8), (-.11, 15.8), (-.11, 8.4), (17.3, 8.4),
           (17.3, 2), (23.91, 2), (23.91, -5.4), (17.3, -5.4),
           (17.3, -9.62), (5.23, -9.62), (5.23, -16.33),
           (.34, -16.33), (.34, -9.62)]
X0, X1 = -17.14, 17.3
Z0, Z1 = -9.6, 8.4
ROOF_THICKNESS = .08
MAX_EXISTING_ROOF_AREA = 15.0


def _transform(part):
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        raise ValueError('invalid transform')
    return t


def _sheet_positions_valid(parts, base, matrix):
    positions = np.array([(_transform(p)[4:] - base[4:]) @ matrix.T
                          for p in parts if p['name'] != WAREHOUSE])
    return bool(np.all(np.abs(positions[:, 0]) < 24)
                and np.all(np.abs(positions[:, 1]) < 16)
                and positions[:, 0].min() < -15 and positions[:, 0].max() > 15
                and positions[:, 1].min() < -8 and positions[:, 1].max() > 6)


def matches(slug, parts):
    if slug != 'vikendi' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        base = _transform(next(p for p in parts if p['name'] == WAREHOUSE))
        matrix = base[:4].reshape(2, 2)
        if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.002):
            return False
        if not .998 < np.linalg.det(matrix) < 1.002:
            return False
        return _sheet_positions_valid(parts, base, matrix)
    except (KeyError, TypeError, ValueError):
        return False


def _footprint(part, matrix, offset):
    if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.03):
        return False
    ring = np.asarray(part['outlines'][0], dtype=float)
    if ring.ndim != 2 or ring.shape[1] != 2 or not np.isfinite(ring).all():
        return False
    actual = Polygon((ring - offset) @ np.linalg.inv(matrix))
    expected = Polygon(OUTLINE)
    return actual.is_valid and actual.symmetric_difference(expected).area < .8


def _sheet_coordinates(parts, house):
    transform = _transform(house)
    inverse = np.linalg.inv(transform[:4].reshape(2, 2))
    height = float(house['origin_height_m'])
    data = []
    for part in parts:
        if part['name'] == WAREHOUSE:
            continue
        pos = (_transform(part)[4:] - transform[4:]) @ inverse
        data.append([pos[0], pos[1], float(part['origin_height_m']) - height])
    return np.asarray(data)


def _fit(parts, house):
    data = _sheet_coordinates(parts, house)
    if not np.isfinite(data).all():
        return None
    # The sheet near z=-3.2 lies on the ridge, not the negative slope.
    left = data[(data[:, 1] < -3.3) & (data[:, 2] > 4)]
    right = data[(data[:, 1] > 1.5) & (data[:, 2] > 4)]
    if len(left) < 14 or len(right) < 12:
        return None
    a = np.polyfit(left[:, 1], left[:, 2], 1)
    b = np.polyfit(right[:, 1], right[:, 2], 1)
    if not (.60 < a[0] < .75 and -.45 < b[0] < -.30):
        return None
    if any(np.max(np.abs(np.polyval(line, row[:, 1]) - row[:, 2])) > .4
           for row, line in ((left, a), (right, b))):
        return None
    ridge = (b[1] - a[1]) / (a[0] - b[0])
    peak = np.polyval(a, ridge)
    if not (-2.8 < ridge < -2 and 10.2 < peak < 10.7):
        return None
    return ridge, peak, np.polyval(a, Z0), np.polyval(b, Z1)


def _covered(old, house):
    faces = np.asarray(old.get('roof_0', np.empty((0, 3, 3))))
    if faces.ndim != 3 or faces.shape[1:] != (3, 3) or not np.isfinite(faces).all():
        raise ValueError('invalid roof geometry')
    region = box(X0, Z0, X1, Z1)
    transform = _transform(house)
    inverse = np.linalg.inv(transform[:4].reshape(2, 2))
    height = float(house['origin_height_m'])
    polys = []
    for face in faces:
        if np.min(face[:, 1]) < height + 4:
            continue
        polygon = Polygon((face[:, (0, 2)] - transform[4:]) @ inverse)
        if polygon.is_valid and polygon.area > .0001 and polygon.intersects(region):
            polys.append(polygon.intersection(region))
    return unary_union(polys).area if polys else 0.0


def _clip(poly, distances):
    result = []
    for i, current in enumerate(poly):
        previous = poly[i - 1]
        a, b = distances[i - 1], distances[i]
        if (a < 0 < b) or (b < 0 < a):
            result.append(previous + (current - previous) * (a / (a - b)))
        if b <= 0:
            result.append(current)
    return np.asarray(result).reshape(-1, 3)


def _partition(poly, normal, limit):
    if len(poly) == 0:
        return poly, poly
    distances = poly @ normal - limit
    if np.max(distances) <= 1e-8:
        return poly, np.empty((0, 3))
    if np.min(distances) >= -1e-8:
        return np.empty((0, 3)), poly
    return _clip(poly, distances), _clip(poly, -distances)


def _under_roof(poly, fit):
    ridge, peak, left, right = fit
    first, second = _partition(poly, np.array([0, 0, 1]), ridge)
    a = (peak - left) / (ridge - Z0)
    b = (right - peak) / (Z1 - ridge)
    first, _ = _partition(first, np.array([0, 1, -a]), left - a * Z0)
    second, _ = _partition(second, np.array([0, 1, -b]), peak - b * ridge)
    return first, second


def _trim_triangle(poly, fit):
    outside = []
    edges = (([-1, 0, 0], -X0), ([1, 0, 0], X1),
             ([0, 0, -1], -Z0), ([0, 0, 1], Z1))
    for normal, limit in edges:
        poly, remainder = _partition(poly, np.asarray(normal), limit)
        if len(remainder) >= 3:
            outside.append(remainder)
    return outside + list(_under_roof(poly, fit))


def _triangles(poly):
    for index in range(1, len(poly) - 1):
        tri = np.asarray([poly[0], poly[index], poly[index + 1]])
        if np.linalg.norm(np.cross(tri[1] - tri[0], tri[2] - tri[0])) > 1e-6:
            yield tri


def _trim_layer(faces, house, fit):
    transform = _transform(house)
    matrix = transform[:4].reshape(2, 2)
    inverse = np.linalg.inv(matrix)
    height = float(house['origin_height_m'])
    result = []
    for face in faces:
        local = np.asarray(face, dtype=float).copy()
        local[:, (0, 2)] = (local[:, (0, 2)] - transform[4:]) @ inverse
        local[:, 1] -= height
        for poly in _trim_triangle(local, fit):
            for tri in _triangles(poly):
                tri[:, (0, 2)] = tri[:, (0, 2)] @ matrix + transform[4:]
                tri[:, 1] += height
                result.append(tri)
    return np.asarray(result, dtype='<f4').reshape(-1, 3, 3)


def build(parts, old, field):
    if not matches('vikendi', parts):
        return None
    try:
        house = next(p for p in parts if p['name'] == WAREHOUSE)
        transform = _transform(house)
        matrix, offset = transform[:4].reshape(2, 2), transform[4:]
        height = float(house['origin_height_m'])
        if not np.isfinite(height) or not _footprint(house, matrix, offset):
            return None
        fit = _fit(parts, house)
        if fit is None or _covered(old, house) > MAX_EXISTING_ROOF_AREA:
            return None
        ridge, peak, left, right = fit
        mesh = Mesh(house)
        mesh.panel([(X0, left, Z0), (X1, left, Z0),
                    (X1, peak, ridge), (X0, peak, ridge)], ROOF_THICKNESS)
        mesh.panel([(X0, peak, ridge), (X1, peak, ridge),
                    (X1, right, Z1), (X0, right, Z1)], ROOF_THICKNESS)
        roof = _trim_layer(old.get('roof_0', ()), house, fit)
        result = {**old, 'roof_0': np.concatenate((roof, mesh.faces('roof_0')))}
        if 'wall_0' in old:
            result['wall_0'] = _trim_layer(old['wall_0'], house, fit)
        return result
    except (KeyError, IndexError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

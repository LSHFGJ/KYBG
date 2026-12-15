"""Restore individually projected sheets of the surveyed Sanhok cottage roof."""
from collections import Counter

import numpy as np
import shapely
from shapely.geometry import Polygon

from forms import Mesh

MODULE = 'SM_DES_Rural_Small_01_Roof_Module_03'
END = 'SM_DES_Rural_Small_01_Roof_Module_04'
PATTERNS = {25: ((5, 4, 5, 4), (1.92, 1.80, 1.48), 7),
            17: ((4, 5, 4), (1.62, 1.63), 4),
            8: ((5,), (), 3)}
ROW_SLOPES = (.37, .52, .82)
BOUNDS = {MODULE: (-.81, -2.67, -.02, .81, .22, .12),
          END: (-.50, -2.67, -.02, .83, .22, .12)}
ROOF_TOP = .12
PRECISION = .001


def _transforms(parts):
    t = np.asarray([p['transform'] for p in parts], dtype=float)
    if t.shape != (len(parts), 6) or not np.isfinite(t).all():
        return None
    first, second = t[:, :2], t[:, 2:4]
    a, b = np.linalg.norm(first, axis=1), np.linalg.norm(second, axis=1)
    if np.any((a < .7) | (a > 1.5) | (b < .65) | (b > 1.3)):
        return None
    unit = first / a[:, None]
    axis = unit[0]
    if np.min(unit @ axis) < .998 or np.any(abs(np.sum(first * second, axis=1)) > .03*a*b):
        return None
    if np.any(np.linalg.det(t[:, :4].reshape(-1, 2, 2)) <= 0):
        return None
    return t, axis


def _layout(parts):
    pattern = PATTERNS.get(len(parts))
    if pattern is None:
        return None
    counts, gaps, ends = pattern
    if Counter(p.get('name') for p in parts) != Counter({MODULE: sum(counts), END: ends}):
        return None
    values = _transforms(parts)
    if values is None:
        return None
    t, axis = values
    center = t[0, 4:]
    cross = np.array([-axis[1], axis[0]])
    xy = t[:, 4:] - center
    x, z = xy @ axis, xy @ cross
    indices = np.array([i for i, p in enumerate(parts) if p['name'] == MODULE])
    result = _rows((x, z), indices, (counts, gaps))
    if result is None:
        return None
    groups, rows = result
    return center, axis, x, groups, rows


def _rows(coordinates, indices, pattern):
    x, z = coordinates
    counts, gaps = pattern
    ordered = indices[np.argsort(x[indices])]
    groups = np.split(ordered, np.cumsum(counts)[:-1])
    rows = np.array([np.mean(x[g]) for g in groups])
    if not np.allclose(np.diff(rows), gaps, atol=.12, rtol=0):
        return None
    if any(np.ptp(x[g]) > .12 for g in groups):
        return None
    if not _row_spacing(z, groups):
        return None
    if np.any((x < rows[0] - 1.0) | (x > rows[-1] + 1.0)):
        return None
    if np.ptp(z) > 10.5 or np.ptp(z) < 6.8:
        return None
    return groups, rows


def _row_spacing(z, groups):
    for group in groups:
        values = np.sort(z[group])
        if not 6.8 < np.ptp(values) < 7.9:
            return False
        gaps = np.diff(values)
        if np.any((gaps < 1.7) | (gaps > 2.6)):
            return False
    return True


def matches(slug, parts):
    if slug != 'sanhok':
        return False
    try:
        return _layout(parts) is not None
    except (KeyError, TypeError, ValueError, IndexError):
        return False


def _height_fit(parts, layout):
    _, _, x, groups, rows = layout
    heights = np.asarray([p['origin_height_m'] for p in parts], dtype=float)
    if not np.isfinite(heights).all():
        return None
    if len(parts) != 25:
        return _wing_fit(x, heights)
    means = np.array([np.mean(heights[g]) for g in groups])
    if any(np.ptp(heights[g]) > .09 for g in groups):
        return None
    slopes = np.diff(means) / np.diff(rows)
    if not np.allclose(slopes, ROW_SLOPES, atol=.08, rtol=0):
        return None
    expected = _height_at(x, rows, (means, slopes))
    if np.max(abs(expected - heights)) > .28:
        return None
    return means, slopes


def _wing_fit(x, heights):
    if np.ptp(x) < .6:
        return None
    design = np.column_stack((x, np.ones(len(x))))
    slope, intercept = np.linalg.lstsq(design, heights, rcond=None)[0]
    if not .70 < slope < .95 or np.max(abs(design @ [slope, intercept] - heights)) > .12:
        return None
    return np.array([slope * x.min() + intercept, slope * x.max() + intercept]), np.array([slope])


def _height_at(x, rows, fit):
    heights, slopes = fit
    index = np.clip(np.searchsorted(rows, x, side='right') - 1, 0, len(slopes) - 1)
    return heights[index] + slopes[index] * (x - rows[index])


def _polygon(part):
    if not np.allclose(part['local_bounds_m'], BOUNDS[part['name']], atol=.02, rtol=0):
        raise ValueError('unexpected sheet bounds')
    if len(part['outlines']) != 1:
        raise ValueError('unexpected sheet outline')
    ring = np.asarray(part['outlines'][0], dtype=float)
    transform = np.asarray(part['transform'], dtype=float)
    local = (ring - transform[4:]) @ np.linalg.inv(transform[:4].reshape(2, 2))
    bounds = part['local_bounds_m']
    if np.any(local < np.array(bounds[:2]) - .03) or np.any(local > np.array(bounds[3:5]) + .03):
        raise ValueError('outline outside source bounds')
    polygon = Polygon(ring)
    if not polygon.is_valid or not .2 < polygon.area < 8:
        raise ValueError('invalid sheet outline')
    return polygon


def _strips(shape, layout, fit):
    center, axis, x, _, rows = layout
    if len(rows) != len(fit[0]):
        rows = np.array([x.min(), x.max()])
    points = shapely.get_coordinates(shape) - center
    across = np.array([-axis[1], axis[0]])
    along = points @ axis
    side = points @ across
    cuts = [along.min() - 1, *rows[1:-1], along.max() + 1]
    for left, right in zip(cuts, cuts[1:]):
        corners = [center + axis * a + across * b for a, b in
                   ((left, side.min()-1), (right, side.min()-1),
                    (right, side.max()+1), (left, side.max()+1))]
        yield shape.intersection(Polygon(corners)), rows


def _surface(shape, layout, fit):
    center, axis = layout[:2]
    mesh = Mesh({'transform': [1, 0, 0, 1, 0, 0], 'origin_height_m': 0})
    for strip, rows in _strips(shape, layout, fit):
        for tri in shapely.get_parts(shapely.constrained_delaunay_triangles(strip)):
            xy = np.asarray(tri.exterior.coords)[:3]
            y = _height_at((xy-center) @ axis, rows, fit) + ROOF_TOP
            points = np.column_stack((xy[:, 0], y, xy[:, 1]))
            mesh.triangle(points, role='roof')
            mesh.triangle(points[::-1], role='roof')
    return mesh.faces('roof_0')


def build(parts, old, field):
    if any(name.startswith('roof_') and len(faces) for name, faces in old.items()):
        return None
    try:
        layout = _layout(parts)
        fit = _height_fit(parts, layout) if layout is not None else None
        if fit is None:
            return None
        polygons = [_polygon(part) for part in parts]
        shape = shapely.union_all(polygons, grid_size=PRECISION)
        faces = _surface(shape, layout, fit)
        cross = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        faces = faces[np.any(cross != 0, axis=1)]
        if not len(faces) or not np.isfinite(faces).all():
            return None
        return {**old, 'roof_0': faces.astype('<f4')}
    except (KeyError, TypeError, ValueError, IndexError, np.linalg.LinAlgError,
            shapely.errors.GEOSException):
        return None

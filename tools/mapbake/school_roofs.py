"""Lower the isolated school roof without changing its pool neighbour."""

import numpy as np
from shapely.geometry import MultiPoint, Polygon
from shapely.ops import unary_union


SPECS = {
    '16_12/b/221': ('SM_Baltic_Unique_School_F01', 4219.93, 3256.01),
    '16_12/b/222': ('SM_Baltic_Unique_School_F02', 4219.93, 3256.01),
    '16_12/b/223': ('SM_Baltic_Unique_School_F03', 4219.93, 3256.01),
    '16_12/b/233': ('SwimmingPool_F01', 4220.81, 3256.08),
    '16_12/b/234': ('SwimmingPool_F02', 4220.81, 3256.08),
}
POOL_MARGIN_M = 2.0
OUTLINE_TOLERANCE_M = .12
# Two courtyard wall returns project up to 0.29 m past the roof edge.
REVEAL_DEPTH_M = .32
DETAIL_MARGIN_M = .5
OLD_WALL_TOP_M = 19.36


def matches(slug, parts):
    if slug != 'erangel' or len(parts) != 24:
        return False
    try:
        selected = {p['key']: p for p in parts if p['key'] in SPECS}
        if len(selected) != len(SPECS) or sum(p['key'] in SPECS for p in parts) != len(SPECS):
            return False
        for key, (name, x, z) in SPECS.items():
            p = selected[key]
            if p['name'] != name or not np.allclose(
                    p['transform'], [-1, 0, 0, -1, x, z], atol=.02, rtol=0):
                return False
        return True
    except (KeyError, TypeError, ValueError):
        return False


def _root(parent, i):
    while parent[i] != i:
        i = parent[i]
    return i


def _components(faces):
    parent = list(range(len(faces)))
    vertices = {}
    for i, face in enumerate(faces):
        for vertex in face:
            key = tuple(np.round(vertex, 3))
            previous = vertices.setdefault(key, i)
            parent[_root(parent, i)] = _root(parent, previous)
    groups = {}
    for i in range(len(faces)):
        groups.setdefault(_root(parent, i), []).append(i)
    return list(groups.values())


def _outline(part):
    polygons = [Polygon(ring).buffer(0) for ring in part['outlines'] if len(ring) >= 3]
    return unary_union(polygons)


def _projection(faces):
    polygons = [Polygon(face[:, (0, 2)]) for face in faces]
    return unary_union([p for p in polygons if p.area > 1e-8])


def _geometry(parts):
    chosen = {p['key']: p for p in parts if p['key'] in SPECS}
    f02 = chosen['16_12/b/222']
    f03 = chosen['16_12/b/223']
    peak = float(f02['vertical_bounds_m'][1])
    other_peak = float(f03['vertical_bounds_m'][1])
    if not np.isfinite([peak, other_peak]).all():
        return None
    if abs(peak - 16.87) > .03 or abs(other_peak - 16.61) > .03:
        return None
    school = unary_union([_outline(f02), _outline(f03)]).buffer(OUTLINE_TOLERANCE_M)
    pool = unary_union([_outline(chosen[k]) for k in ('16_12/b/233', '16_12/b/234')])
    return school, pool.buffer(POOL_MARGIN_M), peak


def _school_component(faces, geometry):
    school, pool, _ = geometry
    groups = _components(faces)
    if len(groups) != 2:
        return None
    selected = []
    for indexes in groups:
        plan = _projection(faces[indexes])
        if not 2000 < plan.area < 4000:
            continue
        if plan.difference(school).area > 1 or plan.intersection(pool).area > .01:
            continue
        selected.append(indexes)
    return selected[0] if len(selected) == 1 else None


def _protected_details(parts, peak):
    protected = []
    for part in parts:
        if part['key'] in SPECS:
            continue
        bounds = np.asarray(part['vertical_bounds_m'], dtype=float)
        if bounds.shape != (2,) or not np.isfinite(bounds).all():
            raise ValueError('invalid detail height')
        if bounds[1] <= peak:
            continue
        shape = _outline(part)
        if shape.is_empty or shape.area <= 0:
            raise ValueError('missing high detail outline')
        protected.append(shape.buffer(DETAIL_MARGIN_M))
    return unary_union(protected)


def _wall_region(parts, faces, *, indexes, geometry):
    school, pool, peak = geometry
    roof = _projection(faces[indexes]).buffer(REVEAL_DEPTH_M)
    return roof.intersection(school.buffer(REVEAL_DEPTH_M)).difference(pool).difference(
        _protected_details(parts, peak))


def _clip_triangle(face, peak):
    vertices = []
    for start, end in zip(face, np.roll(face, -1, axis=0)):
        start_in, end_in = start[1] <= peak, end[1] <= peak
        if start_in:
            vertices.append(start)
        if start_in != end_in:
            t = (peak - start[1]) / (end[1] - start[1])
            vertices.append(start + t * (end - start))
    triangles = [np.array([vertices[0], vertices[i], vertices[i+1]])
                 for i in range(1, len(vertices)-1)]
    return [t for t in triangles if np.linalg.norm(np.cross(t[1]-t[0], t[2]-t[0])) > 1e-7]


def _validated(faces):
    if not isinstance(faces, np.ndarray) or faces.ndim != 3 or faces.shape[1:] != (3, 3):
        raise ValueError('invalid triangles')
    if not len(faces) or not np.isfinite(faces).all():
        raise ValueError('empty or nonfinite triangles')
    return faces


def _clip_walls(faces, region, peak):
    result = []
    for face in _validated(faces):
        high = float(face[:, 1].max())
        projection = MultiPoint(face[:, (0, 2)]).convex_hull
        if peak < high <= OLD_WALL_TOP_M + .03 and region.covers(projection):
            result.extend(_clip_triangle(face, peak))
        else:
            result.append(face)
    return np.asarray(result, dtype=faces.dtype).reshape(-1, 3, 3)


def build(parts, old, field):
    if not matches('erangel', parts):
        return None
    try:
        faces = _validated(old['roof_3'])
        if abs(float(faces[:, :, 1].max()) - 19.8) > .03:
            return None
        geometry = _geometry(parts)
        if geometry is None:
            return None
        indexes = _school_component(faces, geometry)
        if indexes is None or abs(float(faces[indexes, :, 1].max()) - 19.8) > .03:
            return None
        region = _wall_region(parts, faces, indexes=indexes, geometry=geometry)
        walls = _clip_walls(old['wall_2'], region, geometry[2])
        replacement = faces.copy()
        replacement[indexes, :, 1] += geometry[2] - float(faces[indexes, :, 1].max())
        return {**old, 'roof_3': replacement, 'wall_2': walls}
    except (KeyError, TypeError, ValueError):
        return None

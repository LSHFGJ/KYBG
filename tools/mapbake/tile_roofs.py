"""Restore the surveyed Taego palace roof where the complete tile is clear."""
from collections import Counter
import numpy as np
from forms import Mesh, TRIANGLES
from shapely.geometry import Polygon
from shapely.ops import unary_union

LONG = 'SM_roof_giwa_long'
COUNTS = {LONG: 4, 'SM_roof_giwa_windboard': 2,
          'SM_Tiger_Palace_gongpo_01': 13, 'SM_Tiger_Palace_giwa_1F': 6,
          'SM_Tiger_Palace_giwa_1F_corner': 4,
          'SM_Tiger_Temple_Palace_Corridor_01': 1}
BOUNDS = [-.03, -7.01, -4.32, 4.03, 7.01, .11]


def _layout(parts):
    if Counter(p['name'] for p in parts) != COUNTS:
        return None
    roofs = [p for p in parts if p['name'] == LONG]
    transforms = np.asarray([p['transform'] for p in roofs], dtype=float)
    if transforms.shape != (4, 6) or not np.isfinite(transforms).all():
        return None
    matrix = transforms[0, :4].reshape(2, 2)
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.002):
        return None
    if np.linalg.det(matrix) < .99 or not np.allclose(transforms[:, :4], transforms[0, :4], atol=.002):
        return None
    local = (transforms[:, 4:] - transforms[0, 4:]) @ np.linalg.inv(matrix)
    order = np.argsort(local[:, 0])
    if np.max(abs(local[:, 1])) > .03 or not np.allclose(np.diff(local[order, 0]), 4, atol=.03):
        return None
    return [roofs[i] for i in order], matrix


def matches(slug, parts):
    try:
        return slug == 'taego' and _layout(parts) is not None
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _clear(existing, origin, matrix, *, height):
    if existing is None:
        return False
    inverse = np.linalg.inv(matrix)
    for faces in existing.values():
        a = np.asarray(faces)
        if not a.size:
            continue
        if a.ndim != 3 or a.shape[1:] != (3, 3) or not np.isfinite(a).all():
            return False
        local = (a[:, :, (0, 2)] - origin) @ inverse
        overlap = ((local[:, :, 0].max(axis=1) > 0) & (local[:, :, 0].min(axis=1) < 16)
                   & (local[:, :, 1].max(axis=1) > -7) & (local[:, :, 1].min(axis=1) < 7))
        if np.any(overlap & (a[:, :, 1].max(axis=1) > height - 3.8)
                  & (a[:, :, 1].min(axis=1) < height + .5)):
            return False
    return True


def _point(x, z, y, *, frame):
    origin, matrix = frame
    xy = np.array([x, z]) @ matrix + origin
    return [xy[0], y, xy[1]]


def _roof(origin, matrix, height):
    mesh = Mesh({'transform': [1, 0, 0, 1, 0, 0], 'origin_height_m': 0})
    for side in (-7, 7):
        points = [_point(x, z, y-.1, frame=(origin, matrix)) for x, z, y in
                  ((0, 0, height), (16, 0, height),
                   (16, side, height-4.32), (0, side, height-4.32))]
        if side < 0:
            points.reverse()
        mesh.panel(points, .1, role='roof')
    return mesh.faces('roof_0')


def _brackets(parts, origin, matrix, *, height):
    brackets = [p for p in parts if p['name'] == 'SM_Tiger_Palace_gongpo_01']
    positions = []
    for part in brackets:
        if abs(part['origin_height_m'] - (height-7)) > .05:
            return False
        positions.append((np.asarray(part['transform'][4:])-origin) @ np.linalg.inv(matrix))
    return all(min(np.linalg.norm(np.asarray(positions)-corner, axis=1)) < .3
               for corner in ((0,-6),(0,6),(16,-6),(16,6)))


def _wall_contact(old, points, height):
    triangles = []
    for name, faces in old.items():
        if not name.startswith('wall_'):
            continue
        faces = np.asarray(faces)
        if faces.ndim != 3 or faces.shape[1:] != (3, 3):
            return False
        mask = np.max(abs(faces[:,:,1]-height), axis=1) < .035
        triangles.extend(faces[mask])
    bearing = unary_union([Polygon(t[:, (0, 2)]) for t in triangles])
    column = Polygon(points)
    # Check actual contact across the whole base, including seams between wall
    # triangles. Four supported corners alone can hide a large central hole.
    return (column.area > 0 and bearing.covers(column.centroid) and
            bearing.intersection(column).area >= .85*column.area)


def _supports(parts, old, origin, *, matrix, height):
    if not _brackets(parts, origin, matrix, height=height):
        return None
    mesh = Mesh({'transform': [1, 0, 0, 1, 0, 0], 'origin_height_m': 0})
    for x in (.2, 15.8):
        for z in (-5.8, 5.8):
            if not _column(mesh, old, (x,z), frame=(origin,matrix,height)):
                return None
    return mesh.faces('wall_0')


def _column(mesh, old, center, *, frame):
    origin, matrix, height = frame
    x, z = center
    corners = [(x+u,z+v) for u,v in ((-.05,-.05),(.05,-.05),(.05,.05),(-.05,.05))]
    base = height-4.32
    world = [_point(a,b,base,frame=(origin,matrix)) for a,b in corners]
    if not _wall_contact(old, [(p[0],p[2]) for p in world], base):
        return False
    top = [_point(a,b,height-4.32*abs(b)/7-.1,frame=(origin,matrix)) for a,b in corners]
    vertices = np.asarray(world + top)
    for tri in TRIANGLES:
        mesh.triangle(vertices[tri], role='wall')
    return True


def build(parts, old, field, *, existing=None):
    try:
        layout = _layout(parts)
        if layout is None or any(k.startswith('roof_') and len(v) for k, v in old.items()):
            return None
        roofs, matrix = layout
        heights = np.array([p['origin_height_m'] for p in roofs])
        if not np.isfinite(heights).all() or np.ptp(heights) > .03:
            return None
        if any(not np.allclose(p['local_bounds_m'], BOUNDS, atol=.02) for p in roofs):
            return None
        origin = np.asarray(roofs[0]['transform'][4:])
        if not _clear(existing, origin, matrix, height=heights[0]):
            return None
        support = _supports(parts, old, origin, matrix=matrix, height=heights[0])
        if support is None:
            return None
        walls = np.concatenate([old.get('wall_0', np.empty((0,3,3))), support]).astype('<f4')
        return {**old, 'wall_0': walls, 'roof_0': _roof(origin, matrix, heights[0])}
    except (KeyError, TypeError, ValueError, IndexError, np.linalg.LinAlgError):
        return None

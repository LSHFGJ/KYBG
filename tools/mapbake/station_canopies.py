"""Recover isolated Deston charging-station awnings from reviewed source bounds."""
import numpy as np
from shapely.geometry import MultiPoint, box

from forms import Mesh
from pitched import _clip
from survey import heights

NAME = 'Kiki_BC_EVStation_Awning_01'
SOURCE_BOUNDS = np.array([-4., -8.68, 0., 4., 8.66, 9.31])
BOUNDS_TOLERANCE = .03
ORTHOGONAL_TOLERANCE = .015
MIN_SCALE, MAX_SCALE = .3, 1.3
ROOF_LEFT, ROOF_RIGHT = -3.8, 3.8
ROOF_FRONT, ROOF_BACK = -8.48, 8.37
ROOF_THICKNESS = .25
POST_HALF_WIDTH = .25
POST_CENTERS = (-3., 3.)
POST_BASE_SOUTH = -4.56
POST_SLOPE = 1.09 / 3.
COLLISION_MARGIN = .05
MAX_EXTENSION = 12.
MAX_GROUND_RISE = .6
MAX_TERRAIN_RISE = 2.1
MAX_FOOT_SPREAD = .4
CONTACT_CLEARANCE = .12


def _valid_transform(transform):
    basis = transform[:4].reshape(2, 2)
    scales = np.linalg.norm(basis, axis=1)
    if min(scales) < MIN_SCALE or max(scales) > MAX_SCALE:
        return False
    return bool(abs(np.dot(*basis) / np.prod(scales)) < ORTHOGONAL_TOLERANCE
                and np.linalg.det(basis) > 0)


def _valid(part):
    if part['name'] != NAME:
        return False
    bounds = np.asarray(part['local_bounds_m'], dtype=float)
    transform = np.asarray(part['transform'], dtype=float)
    vertical = np.asarray(part['vertical_bounds_m'], dtype=float)
    origin = part['origin_height_m']
    return bool(np.isfinite(np.r_[bounds, transform, vertical, origin]).all()
                and np.max(np.abs(bounds - SOURCE_BOUNDS)) <= BOUNDS_TOLERANCE
                and np.max(np.abs(vertical - (origin + bounds[[2, 5]]))) < BOUNDS_TOLERANCE
                and _valid_transform(transform))


def _roof_occupied(mesh, layers, top):
    # Refuse to add a roof through existing detail, including unrelated buildings.
    inv = np.linalg.inv(mesh.basis)
    roof = box(ROOF_LEFT, ROOF_FRONT, ROOF_RIGHT, ROOF_BACK)
    corners = mesh.world([[x, 0, z] for x in (ROOF_LEFT, ROOF_RIGHT)
                          for z in (ROOF_FRONT, ROOF_BACK)])
    low, high = corners.min(axis=0), corners.max(axis=0)
    for faces in layers.values():
        minimum, maximum = faces.min(axis=1), faces.max(axis=1)
        selected = ((maximum[:, 0] >= low[0]) & (minimum[:, 0] <= high[0]) &
                    (maximum[:, 2] >= low[2]) & (minimum[:, 2] <= high[2]) &
                    (maximum[:, 1] >= mesh.origin[1] + top - ROOF_THICKNESS - COLLISION_MARGIN) &
                    (minimum[:, 1] <= mesh.origin[1] + top + COLLISION_MARGIN))
        for triangle in faces[selected]:
            local = (triangle - mesh.origin) @ inv
            if MultiPoint(local[:, (0, 2)]).convex_hull.intersects(roof):
                return True
    return False


def _nearby(mesh, layers, top):
    corners = mesh.world([[x, y, z] for x in (-3.4, 3.4)
                          for z in (-5.0, 0.) for y in (-MAX_EXTENSION, top)])
    low, high = corners.min(axis=0), corners.max(axis=0)
    selected = []
    for name, faces in layers.items():
        if name == 'Ground':
            continue
        minimum, maximum = faces.min(axis=1), faces.max(axis=1)
        hit = ((maximum >= low) & (minimum <= high)).all(axis=1)
        selected.append(faces[hit])
    return np.concatenate(selected) if selected else np.empty((0, 3, 3), dtype='<f4')


def _foot_points(mesh, levels=(0., 0.)):
    edge = POST_HALF_WIDTH
    offsets = ((0., 0.), (-edge, -edge), (-edge, edge), (edge, -edge), (edge, edge))
    axes = [(x, POST_BASE_SOUTH + POST_SLOPE * max(low, 0.))
            for x, low in zip(POST_CENTERS, levels)]
    local = [[x+dx, 0, z+dz] for x, z in axes for dx, dz in offsets]
    return mesh.world(local)[:, (0, 2)]


def _contact(points, ground, field):
    # The field is a fallback at owner boundaries. The rendered surface is
    # authoritative wherever a terrain triangle covers the foot.
    sampled = np.array([field.sample(x, z) for x, z in points])
    if ground is None or not len(ground):
        return sampled
    actual = heights(ground, points)
    return np.where(np.isfinite(actual), actual, sampled)


def _landings(mesh, faces, field, *, ground):
    origin = mesh.origin[1]
    below = faces[faces[:, :, 1].max(axis=1) <= origin + MAX_GROUND_RISE]
    feet = np.zeros(2)
    for _ in range(5):
        # Above the placement pivot a raked post shifts horizontally.
        points = _foot_points(mesh, feet)
        terrain = _contact(points, ground, field)
        surface = np.maximum(terrain, heights(below, points)).reshape(2, -1)
        if not np.isfinite(surface).all() or np.any(np.ptp(surface, axis=1) > MAX_FOOT_SPREAD):
            return None
        level = surface.min(axis=1) - origin
        if np.any(level < -MAX_EXTENSION) or np.any(level > MAX_TERRAIN_RISE):
            return None
        if np.max(abs(feet - level)) <= .005:
            return level
        feet = level
    return None


def _segment_blocked(local, center, limits, *, slope):
    # Shear the leaning segment upright before clipping. A triangle with a
    # distant high corner need not intersect the column at that height.
    low, high = limits
    vertices = local.copy()
    vertices[:, :, 2] -= slope * vertices[:, :, 1]
    ranges = ((1, low, high),
              (0, center-POST_HALF_WIDTH, center+POST_HALF_WIDTH),
              (2, POST_BASE_SOUTH-POST_HALF_WIDTH, POST_BASE_SOUTH+POST_HALF_WIDTH))
    for axis, start, end in ranges:
        vertices = _clip(vertices, vertices[:, :, axis] - start)
        vertices = _clip(vertices, end - vertices[:, :, axis])
        if not len(vertices):
            return False
    return True


def _blocked(mesh, faces, limits):
    feet, top = limits
    local = (faces.astype(float) - mesh.origin) @ np.linalg.inv(mesh.basis)
    for x, foot in zip(POST_CENTERS, feet):
        start = foot + CONTACT_CLEARANCE
        if start < 0 and _segment_blocked(local, x, (start, 0), slope=0):
            return True
        if _segment_blocked(local, x, (max(start, 0.), top-COLLISION_MARGIN), slope=POST_SLOPE):
            return True
    return False


def _post_segment(mesh, x, ends):
    (low, south), (high, end_south) = ends
    bottom = [(x-POST_HALF_WIDTH, low, south-POST_HALF_WIDTH),
              (x+POST_HALF_WIDTH, low, south-POST_HALF_WIDTH),
              (x+POST_HALF_WIDTH, low, south+POST_HALF_WIDTH),
              (x-POST_HALF_WIDTH, low, south+POST_HALF_WIDTH)]
    upper = [(px, high, z + end_south - south) for px, _, z in bottom]
    mesh._solid(mesh.world(bottom + upper), 'wall')


def _posts(mesh, top, feet):
    for x, foot in zip(POST_CENTERS, feet):
        if foot < 0:
            _post_segment(mesh, x, ((foot, POST_BASE_SOUTH), (0, POST_BASE_SOUTH)))
        low = max(foot, 0.)
        _post_segment(mesh, x, ((low, POST_BASE_SOUTH + POST_SLOPE * low),
                                (top, POST_BASE_SOUTH + POST_SLOPE * top)))


def build(part, layers, field):
    """Return added roof and posts, or None when the source is ambiguous."""
    if not _valid(part):
        return None
    mesh = Mesh(part)
    top = part['local_bounds_m'][5]
    if _roof_occupied(mesh, layers, top):
        return None
    nearby = _nearby(mesh, layers, top)
    feet = _landings(mesh, nearby, field, ground=layers.get('Ground'))
    if feet is None or _blocked(mesh, nearby, (feet, top-ROOF_THICKNESS)):
        return None
    mesh.box((ROOF_LEFT, top-ROOF_THICKNESS, ROOF_FRONT),
             (ROOF_RIGHT, top, ROOF_BACK), role='roof')
    _posts(mesh, top-ROOF_THICKNESS, feet)
    return {name: mesh.faces(name) for name in ('roof_0', 'wall_0')}

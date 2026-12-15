"""Recover isolated Deston charging-station awnings from reviewed source bounds."""
import numpy as np
from shapely.geometry import MultiPoint, box

from forms import Mesh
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
FOOT_PROBE = .15
MAX_EXTENSION = 12.
MAX_GROUND_RISE = .6
MAX_FOOT_SPREAD = .4
CONTACT_CLEARANCE = .12
SEGMENT_HEIGHT = 1.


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
    for faces in layers.values():
        minimum, maximum = faces.min(axis=1), faces.max(axis=1)
        hit = ((maximum >= low) & (minimum <= high)).all(axis=1)
        selected.append(faces[hit])
    return np.concatenate(selected) if selected else np.empty((0, 3, 3), dtype='<f4')


def _foot_points(mesh):
    offsets = [(0., 0.), (-FOOT_PROBE, -FOOT_PROBE), (-FOOT_PROBE, FOOT_PROBE),
               (FOOT_PROBE, -FOOT_PROBE), (FOOT_PROBE, FOOT_PROBE)]
    local = [[x+dx, 0, POST_BASE_SOUTH+dz] for x in POST_CENTERS for dx, dz in offsets]
    return mesh.world(local)[:, (0, 2)]


def _landings(mesh, faces, field):
    points = _foot_points(mesh)
    terrain = np.array([field.sample(x, z) for x, z in points])
    below = faces[faces[:, :, 1].max(axis=1) <= mesh.origin[1] + MAX_GROUND_RISE]
    surface = np.maximum(terrain, heights(below, points)).reshape(2, -1)
    if not np.isfinite(surface).all():
        return None
    feet = surface.max(axis=1)
    if np.any(np.ptp(surface, axis=1) > MAX_FOOT_SPREAD):
        return None
    if np.any(feet < mesh.origin[1] - MAX_EXTENSION):
        return None
    if np.any(feet > mesh.origin[1] + MAX_GROUND_RISE):
        return None
    return feet - mesh.origin[1]


def _segment_blocked(local, x, limits):
    low, high = limits
    south_low = POST_BASE_SOUTH + POST_SLOPE * max(low, 0.)
    south_high = POST_BASE_SOUTH + POST_SLOPE * max(high, 0.)
    footprint = box(x-POST_HALF_WIDTH, south_low-POST_HALF_WIDTH,
                    x+POST_HALF_WIDTH, south_high+POST_HALF_WIDTH)
    possible = local[(local[:, :, 1].max(axis=1) > low) &
                     (local[:, :, 1].min(axis=1) < high)]
    return any(MultiPoint(face[:, (0, 2)]).convex_hull.intersects(footprint)
               for face in possible)


def _blocked(mesh, faces, limits):
    feet, top = limits
    local = (faces.astype(float) - mesh.origin) @ np.linalg.inv(mesh.basis)
    for x, foot in zip(POST_CENTERS, feet):
        start = foot + CONTACT_CLEARANCE
        for low in np.arange(start, top-COLLISION_MARGIN, SEGMENT_HEIGHT):
            high = min(low + SEGMENT_HEIGHT, top-COLLISION_MARGIN)
            if _segment_blocked(local, x, (low, high)):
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
    feet = _landings(mesh, nearby, field)
    if feet is None or _blocked(mesh, nearby, (feet, top-ROOF_THICKNESS)):
        return None
    mesh.box((ROOF_LEFT, top-ROOF_THICKNESS, ROOF_FRONT),
             (ROOF_RIGHT, top, ROOF_BACK), role='roof')
    _posts(mesh, top-ROOF_THICKNESS, feet)
    return {name: mesh.faces(name) for name in ('roof_0', 'wall_0')}

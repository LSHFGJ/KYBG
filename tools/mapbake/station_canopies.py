"""Recover isolated Deston charging-station awnings from reviewed source bounds."""
import numpy as np
from shapely.geometry import MultiPoint, box

from forms import Mesh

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


def _posts(mesh, top):
    end_south = POST_BASE_SOUTH + POST_SLOPE * top
    for x in POST_CENTERS:
        bottom = [(x-POST_HALF_WIDTH, 0, POST_BASE_SOUTH-POST_HALF_WIDTH),
                  (x+POST_HALF_WIDTH, 0, POST_BASE_SOUTH-POST_HALF_WIDTH),
                  (x+POST_HALF_WIDTH, 0, POST_BASE_SOUTH+POST_HALF_WIDTH),
                  (x-POST_HALF_WIDTH, 0, POST_BASE_SOUTH+POST_HALF_WIDTH)]
        upper = [(px, top, z - POST_BASE_SOUTH + end_south) for px, _, z in bottom]
        mesh._solid(mesh.world(bottom + upper), 'wall')


def build(part, layers, field):
    """Return added roof and posts, or None when the source is ambiguous."""
    if not _valid(part):
        return None
    mesh = Mesh(part)
    top = part['local_bounds_m'][5]
    if _roof_occupied(mesh, layers, top):
        return None
    mesh.box((ROOF_LEFT, top-ROOF_THICKNESS, ROOF_FRONT),
             (ROOF_RIGHT, top, ROOF_BACK), role='roof')
    _posts(mesh, top-ROOF_THICKNESS)
    return {name: mesh.faces(name) for name in ('roof_0', 'wall_0')}

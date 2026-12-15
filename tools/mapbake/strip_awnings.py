"""Restore the reviewed Miramar village awning when the source roof is visible."""
import numpy as np
from shapely.geometry import MultiPoint, box
from forms import Mesh

NAME = 'Village_Building_01_2S_Awning'
BOUNDS = np.array([-2.11, -3.43, -3., 2.62, 3.39, 4.87])
ROOF = (-1.85, -2.70, 2.1, 2.70)
TOLERANCE = .4
POSTS = ((-1.9, -1.67), (1.67, 1.95))
ENDS = ((-2.99, -2.68), (2.68, 2.99))


def _basis_valid(transform):
    basis = transform[:4].reshape(2, 2)
    scale = np.linalg.norm(basis, axis=1)
    return bool(np.all((scale > .95) & (scale < 1.05))
                and abs(np.dot(*basis)) < .02 and np.linalg.det(basis) > 0)


def _valid(part):
    if part.get('name') != NAME or part.get('model') != '1lu':
        return False
    try:
        bounds = np.asarray(part['local_bounds_m'], dtype=float)
        transform = np.asarray(part['transform'], dtype=float)
        vertical = np.asarray(part['vertical_bounds_m'], dtype=float)
        origin = float(part['origin_height_m'])
        if bounds.shape != (6,) or transform.shape != (6,) or vertical.shape != (2,):
            return False
        return bool(np.isfinite(np.r_[bounds, transform, vertical, origin]).all()
                    and np.max(abs(bounds - BOUNDS)) < .03
                    and np.max(abs(vertical - (origin + bounds[[2, 5]]))) < .03
                    and _basis_valid(transform))
    except (KeyError, TypeError, ValueError):
        return False


def _visible(mesh, field):
    for x in (-1., 0., 1.):
        for z in (-2., 0., 2.):
            p = mesh.world([[x, 0, z]])[0]
            height = field.sample(p[0], p[2], raw=True)
            if not np.isfinite(height) or abs(height - (mesh.origin[1] + BOUNDS[5])) > TOLERANCE:
                return False
    return True


def _occupied(mesh, layers):
    inverse = np.linalg.inv(mesh.basis)
    footprint = box(*ROOF)
    corners = mesh.world([[x, 0, z] for x in (ROOF[0], ROOF[2]) for z in (ROOF[1], ROOF[3])])
    low, high = corners.min(axis=0), corners.max(axis=0)
    top = mesh.origin[1] + BOUNDS[5]
    for faces in layers.values():
        if not len(faces):
            continue
        minimum, maximum = faces.min(axis=1), faces.max(axis=1)
        selected = ((maximum[:, 0] >= low[0]) & (minimum[:, 0] <= high[0]) &
                    (maximum[:, 2] >= low[2]) & (minimum[:, 2] <= high[2]) &
                    (maximum[:, 1] >= top - .2) & (minimum[:, 1] <= top + .05))
        for triangle in faces[selected]:
            local = (triangle - mesh.origin) @ inverse
            if MultiPoint(local[:, (0, 2)]).convex_hull.intersects(footprint):
                return True
    return False


def _volume_occupied(mesh, layers, bounds, *, bottom, top):
    inverse = np.linalg.inv(mesh.basis)
    x0, z0, x1, z1 = bounds
    corners = mesh.world([[x, 0, z] for x in (x0, x1) for z in (z0, z1)])
    lo, hi = corners.min(axis=0), corners.max(axis=0)
    for name, faces in layers.items():
        if name == 'Ground' or not len(faces):
            continue
        low, high = faces.min(axis=1), faces.max(axis=1)
        mask = ((low[:, 0] < hi[0]) & (high[:, 0] > lo[0]) &
                (low[:, 2] < hi[2]) & (high[:, 2] > lo[2]) &
                (low[:, 1] < top) & (high[:, 1] > bottom))
        for face in faces[mask]:
            local = (face - mesh.origin) @ inverse
            if MultiPoint(local[:, (0, 2)]).convex_hull.intersects(box(*bounds)):
                return True
    return False


def _supports_safe(mesh, layers, field):
    for x0, x1 in POSTS:
        for z0, z1 in ENDS:
            point = mesh.world([[(x0+x1)/2, 0, (z0+z1)/2]])[0]
            ground = field.sample(point[0], point[2], raw=False)
            if not np.isfinite(ground) or not mesh.origin[1]-3.02 <= ground < mesh.origin[1]+2.5:
                return False
            if _volume_occupied(mesh, layers, (x0, z0, x1, z1),
                                bottom=ground+.1, top=mesh.origin[1]+4.72):
                return False
    for z0, z1 in ((-2.90, -2.78), (2.78, 2.90)):
        if _volume_occupied(mesh, layers, (-1.9, z0, 1.95, z1),
                            bottom=mesh.origin[1]+2.88, top=mesh.origin[1]+3.):
            return False
    return True


def restore(part, layers, field):
    """Return added geometry only when the sampled roof is unobscured."""
    if not _valid(part):
        return None
    mesh = Mesh(part)
    if not _visible(mesh, field) or _occupied(mesh, layers) or not _supports_safe(mesh, layers, field):
        return None
    mesh.box((ROOF[0], 4.72, ROOF[1]), (ROOF[2], 4.87, ROOF[3]), role='roof')
    for x0, x1 in POSTS:
        for z0, z1 in ENDS:
            mesh.box((x0, -3., z0), (x1, 4.72, z1))
    for z0, z1 in ((-2.90, -2.78), (2.78, 2.90)):
        mesh.box((-1.9, 2.88, z0), (1.95, 3., z1))
    return {name: mesh.faces(name) for name in ('roof_0', 'wall_0')}

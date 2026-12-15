"""Restore the surveyed standalone Heaven trailer canopy where unoccupied."""
import numpy as np

from forms import Mesh

EXTRA_NAMES = frozenset({'Heaven_Trailer_01', 'Heaven_Trailer_02'})
MAPS = frozenset({'haven', 'deston', 'miramar'})
BOUNDS = [-3.02, -9.02, -.02, 3.02, 11.47, 5.45]
TOP = 5.45
THICKNESS = .08


def _valid(part):
    if part.get('name') != 'Heaven_Trailer_01':
        return False
    try:
        bounds = np.asarray(part['local_bounds_m'], dtype=float)
        transform = np.asarray(part['transform'], dtype=float)
        if bounds.shape != (6,) or transform.shape != (6,):
            return False
        a, b, c, d = transform[:4]
        return (np.isfinite(transform).all() and np.isfinite(part['origin_height_m']) and
                np.allclose(bounds, BOUNDS, atol=.02, rtol=0) and
                np.allclose([a*a+b*b, c*c+d*d, a*c+b*d, abs(a*d-b*c)],
                            [1, 1, 0, 1], atol=.01, rtol=0))
    except (KeyError, TypeError, ValueError):
        return False


def _occupied(layers, mesh):
    low = np.array([-2.8, -.6, -8.8])
    high = np.array([2.8, TOP, 8.8])
    corners = mesh.world([(x, y, z) for x in (low[0], high[0])
                          for y in (low[1], high[1]) for z in (low[2], high[2])])
    inverse = np.linalg.inv(mesh.basis)
    for name, faces in layers.items():
        if name == 'Ground' or not len(faces):
            continue
        triangles = np.asarray(faces)
        nearby = np.all((triangles.max(1) >= corners.min(0)) &
                        (triangles.min(1) <= corners.max(0)), axis=1)
        local = (triangles[nearby] - mesh.origin) @ inverse
        if len(local) and np.any(np.all((local.max(1) >= low) & (local.min(1) <= high), axis=1)):
            return True
    return False


def _ground(field, mesh):
    if field is None:
        return None
    points = mesh.world([(x, 0, z) for x in (-2.6, 2.6) for z in (-8.6, 8.6)])
    ground = np.asarray(field.sample(points[:, 0], points[:, 2], raw=False))
    roof_points = mesh.world([(x, 0, z) for x in (-1.5, 0, 1.5) for z in (-6, 0, 4)])
    raw = np.asarray(field.sample(roof_points[:, 0], roof_points[:, 2], raw=True))
    if (not np.isfinite(ground).all() or not np.isfinite(raw).all() or
            np.any(np.abs(ground - mesh.origin[1]) > .5) or
            np.any(np.abs(raw - (mesh.origin[1] + TOP)) > .8)):
        return None
    return ground - mesh.origin[1]


def restore(part, layers, field):
    if not _valid(part):
        return None
    mesh = Mesh(part)
    ground = _ground(field, mesh)
    if ground is None or _occupied(layers, mesh):
        return None
    # Source roof outline has a two-metre opening near its positive-south end.
    for x1, x2, z1, z2 in [(-2.7, 2.7, -8.7, 6), (-2.7, -1, 6, 8),
                            (1, 2.7, 6, 8), (-2.7, 2.7, 8, 8.7)]:
        mesh.box((x1, TOP-THICKNESS, z1), (x2, TOP, z2), role='roof')
    for index, (x, z) in enumerate(((-2.6, -8.6), (-2.6, 8.6),
                                     (2.6, -8.6), (2.6, 8.6))):
        mesh.box((x-.1, ground[index]-.1, z-.1), (x+.1, TOP-THICKNESS, z+.1))
    return {name: mesh.faces(name) for name in ('roof_0', 'wall_0')}

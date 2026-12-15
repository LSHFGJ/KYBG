"""Restore missing roof panels on the two reviewed Deston trailers."""
import numpy as np

from forms import Mesh

EXTRA_NAMES = frozenset({'Kiki_Trailer', 'Kiki_Trailer_02'})
BOUNDS = {
    'Kiki_Trailer': [-10.68, -1.48, 1.66, 1.63, 1.79, 4.38],
    'Kiki_Trailer_02': [-9.3, -1.48, 1.66, 1.63, 1.48, 4.38],
}
THICKNESS = .08
FLOOR = 1.8


def _valid(part):
    name = part.get('name')
    if name not in EXTRA_NAMES or not np.allclose(part['local_bounds_m'], BOUNDS[name], atol=.02, rtol=0):
        return False
    a, b, c, d, _, _ = part['transform']
    return np.allclose([a*a+b*b, c*c+d*d, a*c+b*d, abs(a*d-b*c)],
                       [1, 1, 0, 1], atol=.01, rtol=0)


def _collision(layers, mesh):
    low = np.array([-9.3, FLOOR-THICKNESS, -1.42])
    high = np.array([1.47, 4.38, 1.42])
    corners = mesh.world([[x, y, z] for x in (low[0], high[0])
                          for y in (low[1], high[1]) for z in (low[2], high[2])])
    world_low, world_high = corners.min(axis=0), corners.max(axis=0)
    inverse = np.linalg.inv(mesh.basis)
    for name, faces in layers.items():
        if not name.startswith(('roof_', 'wall_', 'slab_', 'deck_')) or not len(faces):
            continue
        triangles = np.asarray(faces)
        mins, maxs = triangles.min(axis=1), triangles.max(axis=1)
        nearby = np.all((maxs >= world_low) & (mins <= world_high), axis=1)
        local = (triangles[nearby] - mesh.origin) @ inverse
        if len(local) and np.any(np.all((local.max(axis=1) >= low) &
                                        (local.min(axis=1) <= high), axis=1)):
            return True
    return False


def _terrain_ok(field, mesh):
    if field is None:
        return False
    points = mesh.world([(-8, 0, 0), (-4, 0, 0), (0, 0, 0)])
    ground = np.asarray(field.sample(points[:, 0], points[:, 2], raw=False))
    raw = np.asarray(field.sample(points[:, 0], points[:, 2], raw=True))
    top = mesh.origin[1] + 4.38
    return (np.isfinite(ground).all() and np.isfinite(raw).all() and
            np.all(ground < mesh.origin[1] + FLOOR - THICKNESS) and
            np.all(np.abs(raw - top) <= 1.2))


def restore(part, layers, field):
    if not _valid(part):
        return None
    mesh = Mesh(part)
    if not _terrain_ok(field, mesh) or _collision(layers, mesh):
        return None
    top = part['local_bounds_m'][5]
    bottom = [(-9.3, top-THICKNESS, -1.42), (1.47, top-THICKNESS, -1.42),
              (1.47, top-THICKNESS, 1.42), (-9.3, top-THICKNESS, 1.42)]
    mesh.panel(bottom, THICKNESS)
    mesh.box((-9.3, FLOOR-THICKNESS, -1.42), (1.47, FLOOR, 1.42), role='deck')
    for x in (-9.24, -6.61, -3.88, -1.25, 1.4):
        for z in (-1.38, 1.38):
            mesh.box((x-.04, FLOOR, z-.04), (x+.04, top-THICKNESS, z+.04))
    return {name: mesh.faces(name) for name in ('roof_0', 'deck_0', 'wall_0')}

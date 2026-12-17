"""Restore Haven's omitted steel overpass girders from their source bounds."""
import numpy as np

from forms import Mesh

EXTRA_NAMES = frozenset({'SM_Overpass_Steel_Support_01'})
_BOUNDS = np.array([-1.1, -8., -2.42, .15, 8., 2.37])


def _valid_bounds(part):
    bounds = np.asarray(part['local_bounds_m'], dtype=float)
    vertical = np.asarray(part['vertical_bounds_m'], dtype=float)
    origin = float(part['origin_height_m'])
    return (bounds.shape == (6,) and vertical.shape == (2,) and np.isfinite(origin) and
            np.allclose(bounds, _BOUNDS, atol=.02, rtol=0) and
            np.allclose(vertical, origin + bounds[[2, 5]], atol=.03, rtol=0))


def _valid_transform(part):
    transform = np.asarray(part['transform'], dtype=float)
    if transform.shape != (6,) or not np.isfinite(transform).all():
        return False
    a, b, c, d = transform[:4]
    return (abs(a*a+b*b-1) < .01 and .63 <= c*c+d*d <= 1.01 and
            abs(a*c+b*d) < .01 and a*d-b*c > .7)


def _valid(part):
    try:
        return (part.get('name') in EXTRA_NAMES and _valid_bounds(part) and
                _valid_transform(part))
    except (KeyError, TypeError, ValueError):
        return False


def _clear(mesh, layers):
    # Conservative box intersection avoids adding a second beam or pier.
    low = np.array([-1.1, -2.42, -8.])
    high = np.array([.15, 2.37, 8.])
    corners = mesh.world([[x, y, z] for x in (low[0], high[0])
                          for y in (low[1], high[1]) for z in (low[2], high[2])])
    world_low, world_high = corners.min(axis=0), corners.max(axis=0)
    inverse = np.linalg.inv(mesh.basis)
    for name, values in layers.items():
        if not name.startswith(('wall_', 'roof_', 'deck_', 'slab_')) or not len(values):
            continue
        faces = np.asarray(values)
        mins, maxs = faces.min(axis=1), faces.max(axis=1)
        nearby = np.all((maxs > world_low + .01) & (mins < world_high - .01), axis=1)
        local = (faces[nearby] - mesh.origin) @ inverse
        if len(local) and np.any(np.all((local.max(axis=1) > low + .01) &
                                        (local.min(axis=1) < high - .01), axis=1)):
            return False
    return True


def _terrain_clear(mesh, field):
    if field is None:
        return False
    points = mesh.world([(-.475, -2.42, z) for z in (-7.5, -4., 0., 4., 7.5)])
    ground = np.asarray(field.sample(points[:, 0], points[:, 2], raw=False))
    return bool(np.isfinite(ground).all() and np.all(ground < points[:, 1] - .05))


def restore(part, layers, field):
    if not _valid(part):
        return None
    mesh = Mesh(part)
    if not _terrain_clear(mesh, field) or not _clear(mesh, layers):
        return None
    # Bottom section traces locate the narrow web; roof traces locate top flanges.
    mesh.box((-.55, -2.42, -8.), (-.4, 2.37, 8.))
    for left, right in ((-1.09, -.66), (-.29, .14)):
        mesh.box((left, 2.25, -8.), (right, 2.37, 8.))
    return {'wall_0': mesh.faces('wall_0')}

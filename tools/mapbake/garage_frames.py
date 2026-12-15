"""Conservative partial restoration of paired Rondo garage frames."""
import numpy as np

from forms import Mesh

EXTRA_NAMES = frozenset(f'SM_NE_GarageCFrame_0{i}' for i in range(1, 5))
PAIR = frozenset(('SM_NE_GarageCFrame_01', 'SM_NE_GarageCFrame_04'))
BOUNDS = {
    'SM_NE_GarageCFrame_01': (-6.07, -6.82, .01, 6.07, 6.46, 5.07),
    'SM_NE_GarageCFrame_04': (-6.23, -6.65, 2.36, 6.21, 6.32, 5.1),
}


def _aligned(a, b):
    ta, tb = (np.asarray(p['transform'], dtype=float) for p in (a, b))
    if ta.shape != (6,) or tb.shape != (6,) or not np.isfinite([ta, tb]).all():
        return False
    matrix = ta[:4].reshape(2, 2)
    return (np.allclose(matrix @ matrix.T, np.eye(2), atol=.01) and
            np.linalg.det(matrix) >= .98 and np.allclose(ta, tb, atol=.01, rtol=0))


def matches_pair(parts):
    if len(parts) != 2 or {p.get('name') for p in parts} != PAIR:
        return False
    try:
        a, b = parts
        if not _aligned(a, b):
            return False
        if not np.isfinite([a['origin_height_m'], b['origin_height_m']]).all():
            return False
        if abs(a['origin_height_m'] - b['origin_height_m']) > .01:
            return False
        return all(np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.02, rtol=0)
                   for p in parts)
    except (KeyError, TypeError, ValueError):
        return False


def _boxes(feet):
    # Both 01 sections locate posts at x=±2.94 and z=-6.66/6.30.
    positions = [(x, z) for x in (-2.94, 2.94) for z in (-6.66, 6.30)]
    for (x, z), foot in zip(positions, feet):
        yield ((x-.04, foot, z-.04), (x+.04, 4.98, z+.04), 'wall')
    # A flat approximation of the 04 roof projection, checked against DSM.
    yield ((-4.1, 4.97, -6.65), (4.1, 5.07, 6.30), 'roof')


def _feet(mesh, field):
    if field is None:
        return None
    positions = [(x, 0, z) for x in (-2.94, 2.94) for z in (-6.66, 6.30)]
    samples = mesh.world(positions)
    heights = np.asarray(field.sample(samples[:, 0], samples[:, 2], raw=False))
    offsets = heights - mesh.origin[1]
    roof = mesh.world([(x, 0, z) for x in (-3., 0., 3.) for z in (-4., 0., 4.)])
    surface = np.asarray(field.sample(roof[:, 0], roof[:, 2], raw=True))
    if (heights.shape != (4,) or surface.shape != (9,) or
            not np.isfinite(offsets).all() or not np.isfinite(surface).all() or
            np.any(np.abs(offsets) > .5) or np.any(np.abs(surface - mesh.origin[1] - 5.07) > .25)):
        return None
    return offsets


def _clear(mesh, layers, boxes):
    inverse = np.linalg.inv(mesh.basis)
    for name, faces in layers.items():
        if not name.startswith(('wall_', 'roof_', 'deck_', 'slab_')) or not len(faces):
            continue
        faces = np.asarray(faces)
        center = mesh.origin
        near = np.all((faces.max(axis=1) >= center - [10, 1, 10]) &
                      (faces.min(axis=1) <= center + [10, 6, 10]), axis=1)
        local = (faces[near] - center) @ inverse
        if not len(local):
            continue
        low, high = local.min(axis=1), local.max(axis=1)
        floor = (high[:, 1] <= .15) & (high[:, 1] - low[:, 1] < .02)
        for bottom, top, _ in boxes:
            if np.any(~floor & np.all((high >= bottom) & (low <= top), axis=1)):
                return False
    return True


def restore(parts, layers, field):
    if not matches_pair(parts):
        return None
    part = next(p for p in parts if p['name'].endswith('_01'))
    mesh = Mesh(part)
    feet = _feet(mesh, field)
    if feet is None:
        return None
    boxes = list(_boxes(feet))
    if not _clear(mesh, layers, boxes):
        return None
    for bottom, top, role in boxes:
        mesh.box(bottom, top, role=role)
    return {role: mesh.faces(role) for role in ('wall_0', 'roof_0')}

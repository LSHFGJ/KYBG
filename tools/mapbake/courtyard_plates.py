"""Remove a chimney-induced storey from one repeated Rondo house family."""

from collections import Counter

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union


NAMES = Counter({'SM_NE_HS_Residential_01_S': 1, 'SM_DO_Chimney_02': 1,
                 'SM_NE_HS_Roof_01': 1, 'SM_NE_Furniture_02': 1,
                 'SM_NE_Roof_Deco03': 30})
SHELL = 'SM_NE_HS_Residential_01_S'
CHIMNEY = 'SM_DO_Chimney_02'
CHIMNEY_OFFSET = (-3.0, 8.8)


def _part(parts, name):
    return next(p for p in parts if p['name'] == name)


def matches(slug, parts):
    if slug != 'rondo' or Counter(p.get('name') for p in parts) != NAMES:
        return False
    try:
        shell = np.asarray(_part(parts, SHELL)['transform'], dtype=float)
        chimney = np.asarray(_part(parts, CHIMNEY)['transform'], dtype=float)
        if shell.shape != (6,) or chimney.shape != (6,):
            return False
        if not np.isfinite(shell).all() or not np.isfinite(chimney).all():
            return False
        basis = np.array([[shell[0], shell[2]], [shell[1], shell[3]]])
        if not np.allclose(basis.T @ basis, np.eye(2), atol=.02, rtol=0):
            return False
        offset = np.linalg.solve(basis, chimney[4:] - shell[4:])
        return bool(np.allclose(offset, CHIMNEY_OFFSET, atol=.04, rtol=0))
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _levels(parts):
    try:
        shell = _part(parts, SHELL)
        chimney = _part(parts, CHIMNEY)
        origin = float(shell['origin_height_m'])
        height = float(chimney['origin_height_m'])
        cuts = sorted(float(s['height_m']) - origin for s in shell['sections'])
        chimney_cuts = [float(s['height_m']) for s in chimney['sections']]
        if len(cuts) != 2 or len(chimney_cuts) != 1:
            return None
        if not np.allclose(cuts, [.65, 3.65], atol=.03, rtol=0):
            return None
        if abs(height-origin-5.48) > .03 or abs(chimney_cuts[0]-height) > .03:
            return None
        return origin, height
    except (KeyError, TypeError, ValueError):
        return None


def _valid_polygon(poly):
    return poly.geom_type == 'Polygon' and poly.is_valid and poly.area >= 20


def _top_polygon(faces, height):
    if not isinstance(faces, np.ndarray) or faces.shape != (92, 3, 3):
        return None
    if not np.isfinite(faces).all():
        return None
    if abs(float(faces[:, :, 1].min()) - (height - .22)) > .03:
        return None
    if abs(float(faces[:, :, 1].max()) - height) > .03:
        return None
    top = faces[np.all(np.abs(faces[:, :, 1] - height) < .03, axis=1)]
    if len(top) != 22:
        return None
    poly = unary_union([Polygon(face[:, (0, 2)]) for face in top])
    if not _valid_polygon(poly):
        return None
    return poly


def build(parts, old, field):
    if not matches('rondo', parts):
        return None
    levels = _levels(parts)
    if levels is None:
        return None
    origin, height = levels
    base = _top_polygon(old.get('slab_1'), origin + 3.65)
    upper = _top_polygon(old.get('slab_2'), height)
    if base is None or upper is None:
        return None
    if base.symmetric_difference(upper).area > base.area * .001:
        return None
    return {key: value for key, value in old.items() if key != 'slab_2'}

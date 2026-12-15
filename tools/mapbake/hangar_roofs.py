"""Restore an omitted Miramar roof from its verified model projection."""
import numpy as np
from shapely.geometry import Polygon, box
from forms import Mesh

MODEL = 'Ex_Roof01_under'
BOUNDS = [-3.53, -2.03, -3.36, 3.53, 2.03, 3.2]
THICKNESS = .08
POST_WIDTH = .14


def matches(slug, parts):
    if slug != 'miramar' or len(parts) != 1 or parts[0].get('name') != MODEL:
        return False
    try:
        t = np.asarray(parts[0]['transform'], dtype=float)
        return bool(t.shape == (6,) and np.isfinite(t).all()
                    and abs(np.linalg.det(t[:4].reshape(2, 2))) > .2)
    except (KeyError, TypeError, ValueError):
        return False


def _projection(part):
    if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.02):
        return None
    facets = part['roof_facets']
    if len(facets) != 1 or len(facets[0]['outlines']) != 1:
        return None
    t = np.asarray(part['transform'], dtype=float)
    ring = np.asarray(facets[0]['outlines'][0], dtype=float)
    if ring.shape != (5, 2) or not np.isfinite(ring).all():
        return None
    local = (ring - t[4:]) @ np.linalg.inv(t[:4].reshape(2, 2))
    polygon = Polygon(local)
    reference = box(BOUNDS[0], BOUNDS[1], BOUNDS[3], BOUNDS[4])
    if not polygon.is_valid or polygon.symmetric_difference(reference).area > .1:
        return None
    return local[:4]


def _posts(mesh, field):
    half = POST_WIDTH / 2
    for x in (BOUNDS[0] + half, BOUNDS[3] - half):
        for z in (BOUNDS[1] + half, BOUNDS[4] - half):
            east, _, south = mesh.world([(x, 0, z)])[0]
            bottom = float(field.sample(east, south)) - mesh.origin[1]
            if not np.isfinite(bottom) or not BOUNDS[2] <= bottom < BOUNDS[5] - THICKNESS:
                return False
            mesh.box((x-half, bottom, z-half), (x+half, BOUNDS[5]-THICKNESS, z+half))
    return True


def build(parts, old, field):
    if not matches('miramar', parts) or any(len(v) for v in old.values()) or field is None:
        return None
    try:
        local = _projection(parts[0])
        if local is None or not np.isfinite(parts[0]['origin_height_m']):
            return None
        mesh = Mesh(parts[0])
        if not _posts(mesh, field):
            return None
        mesh.panel([(x, BOUNDS[5]-THICKNESS, z) for x, z in local], THICKNESS)
        return {**old, 'roof_0': mesh.faces('roof_0'), 'wall_0': mesh.faces('wall_0')}
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

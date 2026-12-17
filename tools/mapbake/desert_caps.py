"""Recover a missing Karakin shed roof from the model's roof projection."""
import numpy as np
from engine.meshkit import extrude
from engine.solids import Mesh
from shapely.geometry import Polygon

SHED = 'SM_Summerland_Shed_01'
BOUNDS = [-1.46, -2.08, -3.3, 1.5, 1.37, 4.34]
THICKNESS = .08
HEIGHT_TOLERANCE = .02


def matches(slug, parts):
    if slug != 'karakin' or len(parts) != 1 or parts[0].get('name') != SHED:
        return False
    try:
        t = np.asarray(parts[0]['transform'], dtype=float)
        return bool(t.shape == (6,) and np.isfinite(t).all()
                    and abs(np.linalg.det(t[:4].reshape(2, 2))) > .2)
    except (KeyError, TypeError, ValueError):
        return False


def _projection(part):
    facets = part['roof_facets']
    if len(facets) != 1 or len(facets[0]['outlines']) != 1:
        return None
    polygon = Polygon(facets[0]['outlines'][0])
    if not polygon.is_valid or polygon.area <= 0 or polygon.interiors:
        return None
    scale = abs(np.linalg.det(np.asarray(part['transform'][:4]).reshape(2, 2)))
    if not 6.0 < polygon.area / scale < 8.0:
        return None
    return polygon


def shed_cap(part):
    """Return roof layers for a verified normalized shed, or None if uncertain."""
    try:
        if not matches('karakin', [part]):
            return None
        if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.02):
            return None
        polygon = _projection(part)
        if polygon is None:
            return None
        top = float(part['origin_height_m']) + BOUNDS[5]
        if not np.isfinite(top):
            return None
        mesh = Mesh()
        extrude(mesh, polygon, bottom=top - THICKNESS, top=top)
        if not mesh.indices:
            return None
        faces = np.asarray(mesh.positions, dtype='<f4')[mesh.indices].reshape(-1, 3, 3)
        return {'roof_0': faces}
    except (KeyError, TypeError, ValueError):
        return None


def _supported(part, old, field):
    try:
        walls = np.concatenate([np.asarray(v).reshape(-1, 3) for k, v in old.items()
                                if k.startswith('wall_') and len(v)])
        top = float(part['origin_height_m']) + BOUNDS[5]
        if not np.isfinite(walls).all() or abs(walls[:, 1].max() - top) > HEIGHT_TOLERANCE:
            return False
        polygon = _projection(part)
        point = polygon.representative_point()
        points = list(polygon.exterior.coords) + [(point.x, point.y)]
        ground = [float(field.sample(x, y, raw=False)) for x, y in points]
        return bool(np.isfinite(ground).all() and max(ground) < top - THICKNESS)
    except (AttributeError, KeyError, TypeError, ValueError):
        return False


def build(parts, old, field):
    if not matches('karakin', parts) or any(k.startswith('roof_') and len(v) for k, v in old.items()):
        return None
    if not any(k.startswith('wall_') and len(v) for k, v in old.items()):
        return None
    cap = shed_cap(parts[0])
    return {**old, **cap} if cap and _supported(parts[0], old, field) else None

"""Respect the source roof projection for isolated Karakin shacks."""
import numpy as np
from shapely.geometry import Polygon
from forms import Mesh

NAME = 'Summerland_Building_Shack_01'
BOUNDS = [-3, -1.81, -4, 3, 2.2, 3.8]
ROOF_THICKNESS = .15


def matches(slug, parts):
    if slug != 'karakin' or len(parts) != 1 or parts[0].get('name') != NAME:
        return False
    try:
        t = np.asarray(parts[0]['transform'], dtype=float)
        if t.shape != (6,) or not np.isfinite(t).all():
            return False
        basis = t[:4].reshape(2, 2)
        return bool(np.allclose(basis @ basis.T, np.eye(2), atol=.01)
                    and np.linalg.det(basis) > 0)
    except (KeyError, TypeError, ValueError):
        return False


def build(parts, old, field):
    if not matches('karakin', parts) or 'roof_0' not in old:
        return None
    p = parts[0]
    try:
        if not np.allclose(p['local_bounds_m'], BOUNDS, atol=.02):
            return None
        facets = p['roof_facets']
        if len(facets) != 1 or len(facets[0]['outlines']) != 1:
            return None
        polygon = Polygon(facets[0]['outlines'][0])
        if not polygon.is_valid or not 18 < polygon.area < 35:
            return None
        origin = np.asarray(p['transform'][4:], dtype=float)
        points = np.asarray(polygon.exterior.coords)
        if np.max(np.linalg.norm(points - origin, axis=1)) > 5:
            return None
        mesh = Mesh(p)
        mesh.footprint({'outlines': facets[0]['outlines']}, ROOF_THICKNESS,
                       top=BOUNDS[5], role='roof')
        result = dict(old)
        result['roof_0'] = mesh.faces('roof_0')
        return result
    except (KeyError, TypeError, ValueError, IndexError):
        return None

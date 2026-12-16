"""Add the surveyed Vikendi boardwalk end when its retained neighbour exists.

Pass the latest detail tiles through snapshot.detail and the matching decoded
latest overview through overview.  Returned faces are additions for both views.
"""
import numpy as np
from shapely import make_valid
from shapely.geometry import Polygon
from tiled_pipeline import massing

from deck_joints import footprint
from east_boardwalk import MIN_OVERLAP, _projection
from forms import prism
from mesh_io import read_mesh
from road_grades import _source, _supported
from road_steps import segments

KEY = '3_19'
INDEX = 4
LEVEL = .2
SITE_TOLERANCE = .01
RING = np.array([[788.29, 4907.81], [788.64, 4914.04], [788.59, 4914.18],
                 [790.55, 4914.82], [792.53, 4909.33], [793.13, 4909.54],
                 [794.88, 4903.57], [789.87, 4902.46], [788.29, 4907.81],
                 [790.72, 4908.68], [788.29, 4907.81]])
ANCHOR = np.array([[791.31, 4896.74], [789.87, 4902.46], [794.88, 4903.57],
                   [796.32, 4897.84], [791.31, 4896.74]])


def _known(ring, expected):
    coords = np.asarray(ring, dtype=float)
    return coords.shape == expected.shape and np.allclose(
        coords, expected, rtol=0, atol=SITE_TOLERANCE)


def _site_polygons(repaired):
    polygons = [part for part in repaired.geoms if part.geom_type == 'Polygon']
    if len(polygons) != 1 or any(part.geom_type not in ('Polygon', 'LineString')
                                 for part in repaired.geoms):
        return None
    return polygons


def _site(rings):
    if len(rings) <= INDEX or not _known(rings[INDEX], RING):
        return None
    if not _known(rings[INDEX - 1], ANCHOR):
        return None
    repaired = make_valid(Polygon(rings[INDEX]))
    if repaired.geom_type != 'GeometryCollection':
        return None
    polygons = _site_polygons(repaired)
    if polygons is None:
        return None
    plan, anchor = polygons[0], Polygon(rings[INDEX - 1])
    if not plan.is_valid or not set(segments(plan)).intersection(segments(anchor)):
        return None
    return plan, anchor


def _near(faces, plan):
    x, z, east, south = plan.buffer(.1).bounds
    lo, hi = faces[:, :, ::2].min(axis=1), faces[:, :, ::2].max(axis=1)
    mask = (hi[:, 0] >= x) & (lo[:, 0] <= east) & (hi[:, 1] >= z) & (lo[:, 1] <= south)
    return faces[mask]


def _anchored(views, anchor):
    return all(footprint(_near(faces, anchor), LEVEL).buffer(.002).covers(anchor)
               for faces in views)


def _clear(views, site, field):
    plan, anchor = site
    local = tuple(_near(faces, plan) for faces in views)
    return (_anchored(views, anchor) and _supported(plan, LEVEL, field)
            and all(_projection(faces, plan) < MIN_OVERLAP for faces in local))


def prepare(snapshot, overview):
    """Return (tile, source index, faces) for a validated missing end panel."""
    if snapshot.slug != 'vikendi':
        return []
    rings = snapshot.jobs.get(KEY, {}).get('decks', [])
    site = _site(rings)
    if site is None or 'City_' + KEY not in overview:
        return []
    detail = read_mesh(snapshot.detail(KEY)).get('deck_0')
    far = overview['City_' + KEY]
    if detail is None or far is None:
        return []
    if not _clear((detail, far), site, snapshot.field) or _source(rings[INDEX], snapshot.field):
        return []
    faces = prism(site[0], bottom=LEVEL-massing.SLAB_M, top=LEVEL)
    return [(KEY, INDEX, faces)] if len(faces) else []

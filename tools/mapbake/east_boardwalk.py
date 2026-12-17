"""Surveyed Vikendi boardwalk gaps; prepare against the latest detail and overview."""
import numpy as np
from shapely import polygons, union_all
from shapely.geometry import Polygon
from tiled_pipeline import massing

from forms import prism
from mesh_io import read_mesh
from road_grades import _supported

# Centroid and area fingerprint the exact source outline. Exclude the partly
# occupied 27_19/14 and the uninvestigated spike at 27_20/0.
SITES = (
    ('27_19', 0, 31.4, (6971.75, 4872.09, 28.3)),
    ('27_19', 1, 31.4, (6975.63, 4876.02, 28.4)),
    ('27_19', 2, 31.4, (6979.79, 4879.69, 28.5)),
    ('27_19', 4, 31.4, (6963.34, 4888.49, 105.7)),
    ('27_19', 8, 31.4, (6974.83, 4894.8, 28.2)),
    ('27_19', 11, 31.4, (6992.77, 4907.54, 28.1)),
    ('27_19', 13, 31.4, (6998.09, 4892.14, 28.5)),
    ('27_19', 16, 31.4, (6997.07, 4910.95, 28.2)),
    ('27_19', 17, 31.4, (7001.32, 4914.46, 28.3)),
    ('27_19', 18, 31.4, (7005.49, 4918.03, 28.1)),
    ('27_19', 12, 29.6, (6990.6, 5118.07, 29.1)),
    ('27_19', 19, 29.6, (7006.47, 5109.39, 57.4)),
    ('27_19', 20, 29.6, (6995.96, 5111.69, 56.9)),
    ('27_19', 21, 29.6, (7014.32, 5112.43, 29.3)),
    ('27_19', 22, 29.6, (7020.93, 5117.87, 58.6)),
    ('27_20', 1, 29.6, (7026.37, 5124.41, 27.3)),
)
MIN_OVERLAP = .05
MIN_PROJECTED_NORMAL = 1e-6


def _projection(faces, plan):
    if faces is None or not len(faces):
        return 0.
    if not np.isfinite(faces).all():
        raise ValueError('non-finite mesh')
    bounds = plan.bounds
    lo, hi = faces[:, :, ::2].min(axis=1), faces[:, :, ::2].max(axis=1)
    mask = ((lo[:, 0] < bounds[2]) & (hi[:, 0] > bounds[0]) &
            (lo[:, 1] < bounds[3]) & (hi[:, 1] > bounds[1]))
    selected = faces[mask]
    normal = np.cross(selected[:, 1]-selected[:, 0], selected[:, 2]-selected[:, 0])[:, 1]
    projected = selected[abs(normal) > MIN_PROJECTED_NORMAL, :, ::2]
    if not len(projected):
        return 0.
    return union_all(polygons(projected)).intersection(plan).area


def _free(plan, meshes):
    return all(_projection(faces, plan) < MIN_OVERLAP
               for mesh in meshes for name, faces in mesh.items()
               if name.lower() != 'ground')


def _candidate(snapshot, site, meshes):
    key, index, level, signature = site
    rings = snapshot.jobs.get(key, {}).get('decks', ())
    if index >= len(rings):
        return None
    plan = Polygon(rings[index])
    if not plan.is_valid or plan.is_empty:
        return None
    stats = (plan.centroid.x, plan.centroid.y, plan.area)
    if not np.allclose(stats, signature, rtol=0, atol=(.02, .02, .08)):
        return None
    if massing.deck_mesh({'decks': [rings[index]]}, snapshot.field).indices:
        return None
    if not _supported(plan, level, snapshot.field) or not _free(plan, meshes):
        return None
    return key, index, prism(plan, bottom=level-massing.SLAB_M, top=level)


def prepare(snapshot, overview):
    """Return (tile, ring index, faces); detail and overview must be current.

    Consume both tile meshes after other bridge edits have been applied. Add
    returned faces to both near deck_0 and the corresponding far City layer;
    leave the source rings and all existing meshes intact.
    """
    if snapshot.slug != 'vikendi':
        return []
    keys = {site[0] for site in SITES if site[0] in snapshot.jobs}
    meshes = [read_mesh(snapshot.detail(key)) for key in sorted(keys)]
    meshes += [{name: faces for name, faces in overview.items()
                if name in ('City_27_19', 'City_27_20')}]
    result = [_candidate(snapshot, site, meshes) for site in SITES]
    return [candidate for candidate in result if candidate is not None]

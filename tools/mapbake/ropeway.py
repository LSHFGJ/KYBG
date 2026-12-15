"""Approximate the surveyed high platforms at Vikendi cable stations.

The platform is supported at the four surveyed Support_08 cross sections.
The columns are approximate; unverified space underneath remains open.
"""
import numpy as np
from shapely.geometry import Polygon, box

from forms import Mesh

NAME = 'SM_VK_CableCar_Support_07'
EXTRA_NAMES = frozenset({NAME})
BOUNDS = [-22., -14.09, -5.7, 22., 13.97, 21.65]
# (a, b, c, d, east, south, origin height), paired with Station_03.
SITES = (
    (.676, .7369, -.7369, .676, 2549.33, 3344.07, 95.38),
    (.9098, .4151, -.4151, .9098, 3928.67, 3278.95, 114.86),
    (-.6761, -.7368, .7368, -.6761, 1608.03, 2318.63, 79.29),
    (1., 0., 0., 1., 4026.73, 1237.54, 67.76),
    (-1., 0., 0., -1., 2679.21, 1428.50, 87.70),
    (-.7153, -.6988, .6988, -.7153, 2764.36, 2409.86, 53.65),
    (-.9185, .3954, -.3954, -.9185, 3865.63, 6259.33, 109.10),
    (-.7737, .6336, -.6336, -.7737, 4999.41, 3246.51, 94.91),
    (.9172, -.3984, .3984, .9172, 5145.88, 5707.96, 110.09),
    (-.4108, -.9117, .9117, -.4108, 5446.34, 1540.27, 124.25),
)
HALF_LENGTH, HALF_WIDTH = 20., 12.
TOP, THICKNESS = 21.65, .18
TOLERANCE = .05
POST_X = (-11.80, 10.34)
POST_Z = (-11.79, 11.81)
POST_HALF_X, POST_HALF_Z = .70, .18
MIN_BASE, MAX_GROUND, EMBED = -5.7, 2.62, .1


def _valid(part):
    try:
        if part['name'] != NAME:
            return False
        t = np.asarray(part['transform'], dtype=float)
        h = float(part['origin_height_m'])
        vertical = np.asarray(part['vertical_bounds_m'], dtype=float)
        bounds = np.asarray(part['local_bounds_m'], dtype=float)
        if (t.shape, vertical.shape, bounds.shape) != ((6,), (2,), (6,)):
            return False
        return bool(any(np.allclose(t[:4], site[:4], atol=.002, rtol=0)
                        and np.allclose(t[4:], site[4:6], atol=TOLERANCE, rtol=0)
                        and abs(h - site[6]) <= TOLERANCE
                        for site in SITES)
                    and np.allclose(bounds, BOUNDS, atol=.03, rtol=0)
                    and np.allclose(vertical, h + bounds[[2, 5]], atol=.03, rtol=0))
    except (KeyError, TypeError, ValueError):
        return False


def _surface_ok(mesh, field):
    points = mesh.world([(x, 0, z) for x in (-18, -9, 0, 9, 18)
                         for z in (-12, -6, 0, 6, 12)])
    heights = np.array([field.sample(e, s, raw=True) for e, _, s in points])
    return bool(np.isfinite(heights).all()
                and np.all(np.abs(heights - (mesh.origin[1] + TOP)) < .4))


def _post_base(mesh, field, point):
    x, z = point
    corners = mesh.world([(x + dx, 0, z + dz) for dx in (-.65, .65)
                          for dz in (-.16, .16)])
    ground = np.array([field.sample(e, s, raw=False) - mesh.origin[1]
                       for e, _, s in corners])
    if not np.isfinite(ground).all():
        return None
    base = ground.min() - EMBED
    if base < MIN_BASE or ground.max() > MAX_GROUND or np.ptp(ground) > 1.:
        return None
    return float(base)


def _posts(mesh, field):
    posts = []
    for x in POST_X:
        for z in POST_Z:
            base = _post_base(mesh, field, (x, z))
            if base is None:
                return None
            posts.append((x, z, base))
    return posts


def _region_clear(local, region):
    x, z, X, Z, low, high = region
    lo, hi = local.min(axis=1), local.max(axis=1)
    mask = ((lo[:, 0] <= X) & (hi[:, 0] >= x) & (lo[:, 2] <= Z) &
            (hi[:, 2] >= z) & (lo[:, 1] <= high) & (hi[:, 1] >= low))
    footprint = box(x, z, X, Z)
    return not any(Polygon(face[:, (0, 2)]).convex_hull.intersects(footprint)
                   for face in local[mask])


def _clear(mesh, layers, posts):
    regions = [(-HALF_LENGTH, -HALF_WIDTH, HALF_LENGTH, HALF_WIDTH,
                TOP - THICKNESS - TOLERANCE, TOP + TOLERANCE)]
    regions.extend((x-POST_HALF_X, z-POST_HALF_Z, x+POST_HALF_X, z+POST_HALF_Z,
                    base, TOP-THICKNESS) for x, z, base in posts)
    inverse = np.linalg.inv(mesh.basis)
    for name, faces in layers.items():
        if name == 'Ground' or not len(faces):
            continue
        values = np.asarray(faces)
        low = mesh.origin[1] + min(r[4] for r in regions)
        high = mesh.origin[1] + TOP + TOLERANCE
        mask = (values[:, :, 1].min(axis=1) <= high) & (values[:, :, 1].max(axis=1) >= low)
        local = (values[mask] - mesh.origin) @ inverse
        if any(not _region_clear(local, region) for region in regions):
            return False
    return True


def restore(part, layers, field):
    """Return only a surveyed platform approximation, or None if uncertain."""
    if not _valid(part):
        return None
    mesh = Mesh(part)
    posts = _posts(mesh, field)
    if posts is None or not _surface_ok(mesh, field) or not _clear(mesh, layers, posts):
        return None
    mesh.box((-HALF_LENGTH, TOP - THICKNESS, -HALF_WIDTH),
             (HALF_LENGTH, TOP, HALF_WIDTH), role='deck')
    for x, z, base in posts:
        mesh.box((x-POST_HALF_X, base, z-POST_HALF_Z),
                 (x+POST_HALF_X, TOP-THICKNESS, z+POST_HALF_Z))
    return {name: mesh.faces(name) for name in ('deck_0', 'wall_0')}

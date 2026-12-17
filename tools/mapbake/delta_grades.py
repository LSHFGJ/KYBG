"""Fit Deston road splines to surveyed approaches and changes in level."""
import numpy as np
from shapely.geometry import Polygon, box
from tiled_pipeline.massing import SLAB_M

from forms import prism

WEST_CORNERS = np.array([[6795.88, 4309.89], [6798.51, 4317.34]])
WEST_HEIGHTS = [4.13, 4.61]
STREET_LEVEL = 5.
ENTRY_CLEARANCE = .08


def _shape(ring, bounds):
    plan = Polygon(ring)
    if not plan.is_valid or not np.allclose(plan.bounds, bounds, atol=.02, rtol=0):
        return None
    return plan


def _follows(field, points, levels):
    actual = np.array([field.sample(*p, raw=True) for p in points])
    ground = np.array([field.sample(*p) for p in points])
    return bool(np.all(abs(actual-levels) < .6) and np.all(ground < levels+.08))


def _grade(x):
    # The fence posts fall 0.49 m every 4.3 m. The centre samples give
    # two end heights and the transition from the flat street at the bend.
    return np.interp(x, [6463.61, 6516.2], [5., -.8])


def wall_approach(ring, original, field):
    # The adjacent panel coincides with the 21.2 m destroyed wall. Keep its
    # outline separate. The western cross section meets a bank with a camber.
    plan = _shape(ring, (6795.88, 4293.04, 6862.14, 4317.34))
    if plan is None or original is not None:
        return None
    points = [(6805., 4311.), (6818., 4307.), (6831., 4304.), (6840., 4302.), (6856., 4298.)]
    if not _follows(field, points, STREET_LEVEL):
        return None
    ground = np.array([field.sample(*p) for p in WEST_CORNERS])
    if not np.allclose(ground, WEST_HEIGHTS, atol=.05, rtol=0):
        return None
    faces = prism(plan, bottom=STREET_LEVEL-SLAB_M, top=STREET_LEVEL)
    for point, y in zip(WEST_CORNERS, ground):
        entry = np.all(np.abs(faces[:, :, ::2]-point) < .002, axis=2)
        # Only the first pair of triangles may slope towards the west bank.
        if not entry.any() or faces[entry.any(1), :, 0].max() > 6805.4:
            return None
        faces[:, :, 1][entry] += y + ENTRY_CLEARANCE - STREET_LEVEL
    return faces


def slipway(ring, original, field):
    plan = _shape(ring, (6455.71, 4355.64, 6516.48, 4370.84))
    x = np.arange(6460., 6517., 4.)
    points = np.column_stack((x, 4366.6-(x-6464.)*.012))
    if plan is None or not _follows(field, points, _grade(x)):
        return None
    pad = plan.intersection(box(6455., 4355., 6463.61, 4371.))
    faces = prism(plan.difference(pad), bottom=-SLAB_M, top=0.)
    faces[:, :, 1] += _grade(faces[:, :, 0])
    flat = prism(pad, bottom=5.-SLAB_M, top=5.)
    return np.concatenate([flat, faces])


def terraces(ring, original, field):
    plan = _shape(ring, (6421.71, 1860.3, 6443.12, 2050.88))
    # The outline changes at the same place as the two rows of fences.
    # Preserve the observed ledge instead of adding an unsupported ramp.
    z = np.array([1865., 1900., 1921., 1948., 1954., 1958., 1975., 1998., 2028.])
    points = np.column_stack((np.full_like(z, 6425.8), z))
    if plan is None or not _follows(field, points, np.where(z < 1956.71, 15.4, 21.)):
        return None
    low = plan.intersection(box(6421., 1860., 6430., 1956.71))
    lower = prism(low, bottom=15.4-SLAB_M, top=15.4)
    upper = prism(plan.difference(low), bottom=21.-SLAB_M, top=21.)
    return np.concatenate([lower, upper])


def coast(ring, original, field):
    # Two distinct terraces. The source outline turns at the measured edge,
    # about 15 m before the seam with the lower panel in the next tile.
    plan = _shape(ring, (3068.17, 3835.33, 3165.45, 3866.67))
    points = [(3092., 3859.), (3125., 3852.), (3146., 3845.74),
              (3152., 3843.5), (3158., 3841.4), (3163., 3839.), (3167., 3837.)]
    if plan is None or not _follows(field, points, np.array([32.1]*3 + [24.35]*4)):
        return None
    direction = np.array([2.70, 7.41])
    start = np.array([3148.43, 3840.77])
    cut = Polygon([start-direction, start+direction*2, (3167., 3856.), (3167., 3833.)])
    low = plan.intersection(cut)
    high = plan.difference(low)
    return np.concatenate([prism(high, bottom=32.1-SLAB_M, top=32.1),
                           prism(low, bottom=24.35-SLAB_M, top=24.35)])


def tunnel(ring, original, field):
    # The last few metres are under a 24 m portal. Only sample the road
    # along the common edge and upstream, outside the overhead structure.
    plan = _shape(ring, (5589.2, 3375.89, 5599.18, 3384.89))
    points = [(5587., 3361.), (5591., 3372.), (5590.43, 3378.35),
              (5593.24, 3378.18), (5595.78, 3377.26)]
    if plan is None or not _follows(field, points, 17.5):
        return None
    if not _follows(field, [(5594.26, 3381.), (5595., 3383.)], 24.4):
        return None
    return prism(plan, bottom=17.5-SLAB_M, top=17.5)


def station(ring, original, field):
    # The exposed pavement has a 0.3 m kerb. The old panel sampled the
    # elevated stop as well as the street beneath it.
    plan = _shape(ring, (6190.71, 4403.51, 6198.64, 4409.91))
    road = [(6194.5, z) for z in (4407., 4409., 4415., 4426.)]
    if plan is None or not _follows(field, road, 5.1):
        return None
    if not _follows(field, [(6194.5, 4404.)], 24.3):
        return None
    ground = [field.sample(x, z) for x, z in ring]
    if not np.allclose(ground, 4.8, atol=.05, rtol=0):
        return None
    return prism(plan, bottom=5.1-SLAB_M, top=5.1)

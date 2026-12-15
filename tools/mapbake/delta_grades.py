"""Fit the original Deston waterfront slope and the two wind farm terraces."""
import numpy as np
from shapely.geometry import Polygon, box
from tiled_pipeline.massing import SLAB_M

from forms import prism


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

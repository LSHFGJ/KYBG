"""Grade Rondo's western cross-street approach into the bridge deck."""
import numpy as np
from shapely.geometry import Polygon

from bay_bridge import FRAME, ORIGIN, SPLINE
from forms import prism
from survey import heights

LOW, HIGH, DEPTH = 2.7, 5.2, .38
CLEAR_SIDE = 14.5  # 13.5 m bridge envelope plus 1 m clearance
TOLERANCE = .03


def _local(points):
    return (np.asarray(points) - ORIGIN) @ FRAME.T


def _fraction(points):
    local = _local(points)
    west = _local(SPLINE[[1, 2]])
    edge = np.interp(local[:, 0], west[:, 0], west[:, 1])
    return np.clip((edge-local[:, 1]) / (edge-CLEAR_SIDE), 0., 1.)


def _matches(ring, original):
    ring = np.asarray(ring, dtype=float)
    faces = np.asarray(original)
    if ring.shape not in ((4, 2), (5, 2)) or faces.shape != (12, 3, 3):
        return False
    if not np.isfinite(ring).all() or not np.isfinite(faces).all():
        return False
    plan = Polygon(ring)
    if not plan.is_valid or plan.symmetric_difference(Polygon(SPLINE)).area > .1:
        return False
    vertices = faces.reshape(-1, 3)
    if not np.all(np.min(np.linalg.norm(vertices[:, None, ::2]-SPLINE[None, :, :], axis=2), axis=1) < TOLERANCE):
        return False
    levels = np.min(abs(vertices[:, 1, None]-[HIGH-DEPTH, HIGH]), axis=1)
    probes = np.array([SPLINE.mean(axis=0), *(SPLINE*.8+SPLINE.mean(axis=0)*.2)])
    return bool(np.max(levels) < TOLERANCE and np.allclose(heights(faces, probes), HIGH, atol=TOLERANCE, rtol=0))


def _ground_clear(field):
    for across in np.linspace(.05, .95, 5):
        west = SPLINE[1]*(1-across) + SPLINE[2]*across
        east = SPLINE[0]*(1-across) + SPLINE[3]*across
        points = np.array([west*(1-t)+east*t for t in np.linspace(.02, .98, 7)])
        ground = np.array([field.sample(*point) for point in points])
        bottom = LOW + (HIGH-LOW)*_fraction(points)-DEPTH
        if not np.isfinite(ground).all() or np.any(ground > bottom-.1):
            return False
    return True


def _cut(a, b):
    sides = _local([a, b])[:, 1]
    return a + (b-a)*(sides[0]-CLEAR_SIDE)/(sides[0]-sides[1])


def replace(ring, original, field):
    """Return a graded solid only for the surveyed original road and terrain."""
    if not _matches(ring, original) or not _ground_clear(field):
        return None
    east_n, west_n, west_s, east_s = SPLINE
    cut_n, cut_s = _cut(west_n, east_n), _cut(west_s, east_s)
    ramp = prism(Polygon([west_n, west_s, cut_s, cut_n]), bottom=HIGH-DEPTH, top=HIGH)
    flat = prism(Polygon([cut_n, cut_s, east_s, east_n]), bottom=HIGH-DEPTH, top=HIGH)
    vertices = ramp.reshape(-1, 3)
    vertices[:, 1] -= (HIGH-LOW)*(1-_fraction(vertices[:, ::2]))
    return np.concatenate((ramp, flat)).astype('<f4')

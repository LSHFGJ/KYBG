"""Open the surveyed Rondo curved bridge pair without touching nearby decks."""
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

from deck_joints import footprint
from forms import prism

NAME = 'SM_NE_Bridge_Curve_Angle30'
FRAMES = ((.866, -.5, .5, .866, 4429.41, 3288.69),
          (.5, -.866, .866, .5, 4423.96, 3294.15))
BOUNDS = (0., -12.34, -4.3, 13.63, 12.68, .33)
SAMPLES = ((4432.7, 3287.9), (4422.71, 3289.34), (4429.41, 3288.69))
TOP = 32.28
THICKNESS = .38
SEAM_OVERLAP = .02


def _same(part, frame):
    try:
        actual = np.asarray(part['transform'], dtype=float)
        return (part['name'] == NAME and actual.shape == (6,) and
                np.isfinite(actual).all() and
                np.allclose(actual, frame, atol=.015, rtol=0))
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    return (slug == 'rondo' and len(parts) == 2 and
            all(sum(_same(part, frame) for part in parts) == 1 for frame in FRAMES))


def _valid_field(field):
    for east, south in SAMPLES:
        ground = float(field.sample(east, south, raw=False))
        raw = float(field.sample(east, south, raw=True))
        if not np.isfinite((ground, raw)).all():
            return False
        if ground > TOP - 3. or abs(raw - TOP) > .3:
            return False
    return True


def _outline(part):
    if (abs(float(part['origin_height_m']) - 31.95) > .03 or
            not np.allclose(part['local_bounds_m'], BOUNDS, atol=.03, rtol=0)):
        raise ValueError('unexpected bridge dimensions')
    rings = part['outlines']
    if len(rings) != 1:
        raise ValueError('unexpected bridge footprint')
    polygon = Polygon(rings[0]).buffer(0)
    if polygon.geom_type != 'Polygon' or not 180. < polygon.area < 220.:
        raise ValueError('unexpected bridge footprint area')
    return polygon


def _orient_deck(faces):
    normals = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
    top = np.all(np.abs(faces[:, :, 1] - TOP) < .001, axis=1)
    bottom = np.all(np.abs(faces[:, :, 1] - (TOP - THICKNESS)) < .001, axis=1)
    flip = (top & (normals[:, 1] < 0)) | (bottom & (normals[:, 1] > 0))
    faces[flip] = faces[flip][:, (0, 2, 1)]
    return faces


def build(parts, old, field, *, existing=None):
    if not matches('rondo', parts) or not old or set(old) != {'wall_0', 'roof_0'} or field is None:
        return None
    try:
        if not _valid_field(field):
            return None
        plan = unary_union([_outline(part) for part in parts]).buffer(SEAM_OVERLAP)
        plan = plan.difference(footprint(existing, 32.30))
        deck = prism(plan, bottom=TOP-THICKNESS, top=TOP)
        return {'deck_0': _orient_deck(deck)} if len(deck) else None
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

"""Limit ship-section upper plates to the reviewed ship hull footprint."""
import numpy as np

from forms import prism
import ship_platforms as platforms

UPPER_OFFSET = 11.4
THICKNESS = .22


def matches(slug, parts):
    return platforms.matches(slug, parts)


def _plate(faces, base, *, spec, bounds):
    if not isinstance(faces, np.ndarray) or faces.shape != (spec[0], 3, 3):
        raise ValueError('unexpected plate')
    if not np.isfinite(faces).all():
        raise ValueError('nonfinite plate')
    low, top = float(faces[:, :, 1].min()), float(faces[:, :, 1].max())
    if abs(top - base - UPPER_OFFSET) > platforms.TOL or abs(top-low-THICKNESS) > platforms.TOL:
        raise ValueError('unexpected plate height')
    shape = platforms._top_shape(faces, top)
    if (not shape.is_valid or abs(shape.area-spec[1]) > 1
            or not np.allclose(shape.bounds, bounds, atol=.08, rtol=0)):
        raise ValueError('unexpected plate footprint')
    return shape, low, top


def _trim(shape, footprint, low, *, top):
    kept = shape.intersection(footprint)
    if not kept.is_valid or abs(kept.area-footprint.area) > .6:
        raise ValueError('unexpected hull overlap')
    trimmed = prism(kept, bottom=low, top=top)
    if not len(trimmed) or not np.isfinite(trimmed).all():
        raise ValueError('invalid plate')
    return trimmed


def build(parts, old, field):
    if not matches('taego', parts) or not isinstance(old, dict):
        return None
    try:
        base, _, bounds = platforms._hulls(parts)
        spec = platforms._spec(parts)
        ship = next(p for p in parts if p['name'] == platforms.SHIP21)
        footprint, = platforms._ship_shapes([ship])
        shape, low, top = _plate(old['slab_3'], base, spec=spec, bounds=bounds)
        return {**old, 'slab_3': _trim(shape, footprint, low, top=top)}
    except (KeyError, TypeError, ValueError, IndexError, StopIteration):
        return None

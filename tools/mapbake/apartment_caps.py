"""Flatten the verified Haven Apartment01 full-footprint hip roofs."""
from collections import Counter

import numpy as np
from shapely import intersects_xy
from shapely.geometry import Polygon
from shapely.ops import unary_union

from forms import Mesh

PREFIX = 'SM_HVN_Apartment01_'
F01, F02, FAKE, F03 = (PREFIX + suffix for suffix in ('F01', 'F02', 'F02_fake', 'F03'))
# Three reviewed placements and the number of genuine and proxy middle floors.
SITES = ((483.65, 832.25, 2, 4), (620.05, 725.34, 3, 6),
         (740.20, 723.70, 2, 2))
BOUNDS = np.array([-22.35, -26.84, .05, 22.89, 26.91, 3.72])
THICKNESS = .08
SAMPLE_STEP = 2.0
INSET = 2.0
HEIGHT_TOLERANCE = .5
MIN_AGREEMENT = .9


def _placement(transforms):
    if transforms.ndim != 2 or transforms.shape[1] != 6:
        return False
    if not np.isfinite(transforms).all():
        return False
    t = transforms[0]
    matrix = t[:4].reshape(2, 2)
    return (np.allclose(transforms, t, atol=.001, rtol=0)
            and np.allclose(matrix @ matrix.T, np.eye(2), atol=.003, rtol=0)
            and np.linalg.det(matrix) >= .99)


def _site(names, transform):
    for x, z, real, fake in SITES:
        expected = Counter({F01: 1, F02: real, FAKE: fake, F03: 1})
        if names == expected and np.allclose(transform[4:], (x, z), atol=.02, rtol=0):
            return True
    return False


def matches(slug, parts):
    if slug != 'haven' or not parts:
        return False
    try:
        names = Counter(p['name'] for p in parts)
        transforms = np.asarray([p['transform'] for p in parts], dtype=float)
        return _placement(transforms) and _site(names, transforms[0])
    except (KeyError, TypeError, ValueError):
        return False


def _heights_match(part, layers):
    roof, wall, slab = layers
    y = part['origin_height_m']
    lo, hi = roof[:, :, 1].min(), roof[:, :, 1].max()
    actual = (lo, hi, wall[:, :, 1].max(), slab[:, :, 1].max())
    expected = (y + .05, y + 3.72, hi, y + .14)
    return np.all(np.abs(np.subtract(actual, expected)) < (.03, .03, .05, .06))


def _candidate(part, old, level):
    key = 'roof_' + level
    roof = old.get(key)
    wall = old.get('wall_' + level)
    slab = old.get('slab_' + level)
    if roof is None or wall is None or slab is None or roof.shape != (6, 3, 3):
        return None
    if not all(np.isfinite(v).all() and len(v) for v in (roof, wall, slab)):
        return None
    if not _heights_match(part, (roof, wall, slab)):
        return None
    a, b, c = roof.transpose(1, 0, 2)
    area = np.abs(np.cross(b-a, c-a)[:, 1]).sum() / 2
    return key if 2300 < area < 2450 else None


def _bad_roof(part, old):
    if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.02, rtol=0):
        return None
    candidates = [_candidate(part, old, key[5:]) for key in old if key.startswith('roof_')]
    found = [key for key in candidates if key is not None]
    return found[0] if len(found) == 1 else None


def _projection(part, roof):
    triangles = [Polygon(face[:, (0, 2)]) for face in roof]
    poly = unary_union([p for p in triangles if p.area > 0])
    if poly.geom_type != 'Polygon' or not poly.is_valid or len(poly.interiors):
        return None
    outline = Polygon(part['outlines'][0])
    if not outline.is_valid or outline.area <= 0:
        return None
    if poly.symmetric_difference(outline).area / outline.area > .05:
        return None
    return poly


def _surface_matches(field, poly, peak):
    inside = poly.buffer(-INSET)
    if inside.is_empty:
        return False
    x0, z0, x1, z1 = inside.bounds
    x, z = np.meshgrid(np.arange(x0, x1, SAMPLE_STEP), np.arange(z0, z1, SAMPLE_STEP))
    mask = intersects_xy(inside, x, z)
    if mask.sum() < 100:
        return False
    values = np.asarray(field.sample(x[mask], z[mask], raw=True))
    return bool(values.shape == x[mask].shape and np.isfinite(values).all()
                and np.mean(np.abs(values - peak) <= HEIGHT_TOLERANCE) >= MIN_AGREEMENT)


def build(parts, old, field):
    if not matches('haven', parts):
        return None
    try:
        part = next(p for p in parts if p['name'] == F03)
        key = _bad_roof(part, old)
        if key is None:
            return None
        polygon = _projection(part, old[key])
        peak = part['origin_height_m'] + BOUNDS[5]
        if polygon is None or not _surface_matches(field, polygon, peak):
            return None
        mesh = Mesh(part)
        mesh.footprint({'outlines': [np.asarray(polygon.exterior.coords)]}, THICKNESS,
                       top=BOUNDS[5], role='roof')
        return {**old, key: mesh.faces('roof_0')}
    except (AttributeError, KeyError, TypeError, ValueError, StopIteration):
        return None

"""Replace two surveyed Rondo canal bridge masses with open decks."""
import numpy as np
from forms import Mesh

NAME = 'SM_NE_Bridge_Wide24m'
SITES = ((.585, -.41, .574, .819, 6407.12, 3438.44),
         (.63, -.412, .547, .837, 6486.76, 3383.88))
HEIGHTS = (3.04, 2.35)
BOUNDS = (-16., -12.34, -4.3, 16., 12.34, .33)
TOP, THICKNESS = .33, .25
# The first bridge has an independent stair reaching z=11.562.
HALF_LENGTH, HALF_WIDTH = 16., 11.5
BANK, RAMP_WIDTH = 20., 10.
WIDTHS = (-RAMP_WIDTH, -5., 0., 5., RAMP_WIDTH)
OVERLAP = .05


def _site(parts):
    if len(parts) != 1 or parts[0].get('name') != NAME:
        return None
    try:
        frame = np.asarray(parts[0]['transform'], dtype=float)
        if frame.shape != (6,) or not np.isfinite(frame).all():
            return None
        return next((i for i, site in enumerate(SITES)
                     if np.allclose(frame, site, atol=.025, rtol=0)), None)
    except (TypeError, ValueError, KeyError):
        return None


def matches(slug, parts):
    return slug == 'rondo' and _site(parts) is not None


def _sample(mesh, field, point, *, raw=False):
    x, z = point
    east, _, south = mesh.world([(x, 0., z)])[0]
    return float(field.sample(east, south, raw=raw)) - mesh.origin[1]


def _valid_field(mesh, field):
    for x in (-8., 0., 8.):
        for z in (-8., 0., 8.):
            raw = _sample(mesh, field, (x, z), raw=True)
            ground = _sample(mesh, field, (x, z))
            if not np.isfinite([raw, ground]).all():
                return False
            if abs(raw - TOP) > .2 or ground > TOP - .25:
                return False
    for x in (-BANK, -18., -HALF_LENGTH, HALF_LENGTH, 18., BANK):
        for z in WIDTHS:
            ground = _sample(mesh, field, (x, z))
            if not np.isfinite(ground) or not TOP - 1. <= ground <= TOP:
                return False
    return True


def _valid_old(old, mesh):
    if set(old) != {'wall_0', 'roof_0'}:
        return False
    try:
        if any(np.asarray(old[k]).shape != (n, 3, 3)
               for k, n in (('wall_0', 12), ('roof_0', 6))):
            return False
        faces = np.concatenate([np.asarray(v, dtype=float) for v in old.values()])
        if faces.ndim != 3 or faces.shape[1:] != (3, 3) or not np.isfinite(faces).all():
            return False
        local = (faces - mesh.origin) @ np.linalg.inv(mesh.basis)
        low, high = local.min(axis=(0, 1)), local.max(axis=(0, 1))
        return np.allclose(low, (-16., -4.3, -12.34), atol=.04, rtol=0) and np.allclose(
            high, (16., .33, 12.34), atol=.04, rtol=0)
    except (ValueError, TypeError, np.linalg.LinAlgError):
        return False


def _ramp(mesh, field, sign):
    widths = WIDTHS
    bank = [_sample(mesh, field, (sign * BANK, z)) - OVERLAP for z in widths]
    middle = [max((TOP + bank[i]) / 2.,
                  _sample(mesh, field, (sign * 18., z)) + .03)
              for i, z in enumerate(widths)]
    rows = [(sign * HALF_LENGTH, [TOP] * len(widths)), (sign * 18., middle),
            (sign * BANK, bank)]
    for first, last in zip(rows, rows[1:]):
        _ramp_row(mesh, first, last)


def _ramp_row(mesh, first, last):
    widths = WIDTHS
    if first[0] > last[0]:
        first, last = last, first
    for i in range(len(widths) - 1):
        z1, z2 = widths[i:i+2]
        points = [(first[0], first[1][i]-THICKNESS, z1),
                  (last[0], last[1][i]-THICKNESS, z1),
                  (last[0], last[1][i+1]-THICKNESS, z2),
                  (first[0], first[1][i+1]-THICKNESS, z2)]
        mesh.panel(points, THICKNESS, role='deck')


def build(parts, old, field):
    index = _site(parts)
    if index is None or field is None or not old:
        return None
    try:
        part = parts[0]
        if abs(float(part['origin_height_m']) - HEIGHTS[index]) > .03:
            return None
        if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.03, rtol=0):
            return None
        mesh = Mesh(part)
        if not _valid_old(old, mesh) or not _valid_field(mesh, field):
            return None
        mesh.box((-HALF_LENGTH, TOP-THICKNESS, -HALF_WIDTH),
                 (HALF_LENGTH, TOP, HALF_WIDTH), role='deck')
        _ramp(mesh, field, -1)
        _ramp(mesh, field, 1)
        faces = mesh.faces('deck_0')
        if np.linalg.det(mesh.basis) < 0:
            faces = faces[:, (0, 2, 1)]
        return {'deck_0': faces}
    except (KeyError, TypeError, ValueError, OverflowError, np.linalg.LinAlgError):
        return None

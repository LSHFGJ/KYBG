"""Open the two surveyed Rondo bridge spans while retaining their side ramps."""
import numpy as np

from shapely.geometry import Polygon

from forms import Mesh, prism

NAME = 'SM_NE_Bridge_Wide24m_Off'
SITES = ((0., 1., -1., 0., 4523.87, 3385.33),
         (0., -1., -1., 0., 4523.86, 3806.86))
BOUNDS = (0., -24.81, -4.3, 56., 12.34, .33)
HALF_WIDTH = 10.
START, END = -8., 64.
TOP = .33
THICKNESS = .25
BANK_OVERLAP = .1
SEAM_OVERLAP = .03


def _site(parts):
    if len(parts) != 1 or parts[0].get('name') != NAME:
        return False
    try:
        frame = np.asarray(parts[0]['transform'], dtype=float)
        return (frame.shape == (6,) and np.isfinite(frame).all() and
                any(np.allclose(frame, site, atol=.025, rtol=0) for site in SITES))
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    return slug == 'rondo' and _site(parts)


def _valid_sample(point, values, top):
    x, z = point
    ground, raw = values
    if not np.isfinite(values).all() or ground > top + .15:
        return False
    if abs(raw - top) > .3:
        return False
    if x in (START, END) and abs(ground - top) > .25:
        return False
    return not (x == 28. and z == 0. and ground > top - 3.)


def _heights(mesh, field, point):
    east, _, south = mesh.world([(point[0], 0., point[1])])[0]
    return (float(field.sample(east, south, raw=False)),
            float(field.sample(east, south, raw=True)))


def _valid_field(mesh, field):
    top = mesh.origin[1] + TOP
    for x in np.arange(START, END + 1., 4.):
        for z in (-HALF_WIDTH, 0., HALF_WIDTH):
            if not _valid_sample((x, z), _heights(mesh, field, (x, z)), top):
                return False
    return True


def _abutments(faces, mesh):
    local = (faces - mesh.origin) @ np.linalg.inv(mesh.basis)
    ends = np.any([np.all(abs(local[:, :, 0]-x) < .02, axis=1) for x in (0., 56.)], axis=0)
    return faces[ends]


# Endpoints of the angled exit in the surveyed outline. Both pieces use
# the same local shape, with mirrored placements on opposite banks.
INNER = np.array([54.07, -15.45])
OUTER = np.array([52.65, -23.49])
FORWARD = np.array([8.04, -1.42]) / np.linalg.norm(OUTER-INNER)


def _platform(part, mesh):
    ring, = part['outlines']
    local = (np.asarray(ring)-mesh.origin[::2]) @ np.linalg.inv(mesh.basis[::2, ::2])
    shape = Polygon(local)
    if not shape.is_valid or not 1672 < shape.area < 1676:
        raise ValueError('unexpected side branch footprint')
    if any(np.min(np.linalg.norm(local-tip, axis=1)) > .025 for tip in (INNER, OUTER)):
        raise ValueError('missing side exit')
    slab = prism(shape, bottom=TOP-THICKNESS, top=TOP)
    return mesh.world(slab).astype('<f4')


def _bank(mesh, field):
    # The inner bank is 6 m from the outline, the outer one is 10 m away.
    # Follow the continuous shelf on both sites, past isolated high samples.
    center = (INNER + OUTER) / 2
    side = np.array([-FORWARD[1], FORWARD[0]])
    top = mesh.origin[1] + TOP
    points = []
    for offset in np.linspace(3., -3., 5):
        x, z = center + offset*side + (8. - offset*2/3)*FORWARD
        levels = _heights(mesh, field, (x, z))
        if not np.allclose(levels, top, atol=.25, rtol=0):
            raise ValueError('no continuous bank under side exit')
        points.append((x, TOP-THICKNESS, z))
    return points


def _side_exit(mesh, field):
    points = np.linspace(INNER, OUTER, 5)
    bank = _bank(mesh, field)
    for i, (first, second) in enumerate(zip(points, points[1:])):
        along = (first + second)/2 - FORWARD*5
        if abs(_heights(mesh, field, along)[1] - mesh.origin[1] - TOP) > .35:
            raise ValueError('unexpected road level along the exit')
        start = [(x, TOP-THICKNESS, z) for x, z in (first, second)]
        mesh.panel([*start, bank[i+1], bank[i]], THICKNESS, role='deck')


def _approach(mesh, field, *, endpoint, inner):
    widths = (-HALF_WIDTH, 0., HALF_WIDTH)
    heights = [min(TOP, _heights(mesh, field, (endpoint, z))[0] -
                   mesh.origin[1] - BANK_OVERLAP) for z in widths]
    for i, (left, right) in enumerate(zip(widths, widths[1:])):
        bank = (endpoint, heights[i] - THICKNESS, heights[i+1] - THICKNESS)
        join = (inner, TOP - THICKNESS, TOP - THICKNESS)
        first, last = sorted((bank, join))
        mesh.panel([(first[0], first[1], left), (last[0], last[1], left),
                    (last[0], last[2], right), (first[0], first[2], right)],
                   THICKNESS, role='deck')


def _valid_input(parts, old, field):
    layers = {'wall_0', 'roof_0'}
    return _site(parts) and bool(old) and field is not None and set(old) == layers


def build(parts, old, field):
    if not _valid_input(parts, old, field):
        return None
    try:
        part = parts[0]
        if (abs(float(part['origin_height_m']) - 31.95) > .03 or
                not np.allclose(part['local_bounds_m'], BOUNDS, atol=.03, rtol=0)):
            return None
        mesh = Mesh(part)
        if not _valid_field(mesh, field):
            return None
        result = {'wall_0': _abutments(old['wall_0'], mesh)}
        platform = _platform(part, mesh)
        _side_exit(mesh, field)
        _approach(mesh, field, endpoint=START, inner=SEAM_OVERLAP)
        _approach(mesh, field, endpoint=END, inner=56. - SEAM_OVERLAP)
        deck = np.concatenate([platform, mesh.faces('deck_0')])
        result['deck_0'] = deck[:, (0, 2, 1)] if np.linalg.det(mesh.basis) < 0 else deck
        return result
    except (KeyError, TypeError, ValueError, OverflowError, np.linalg.LinAlgError):
        return None

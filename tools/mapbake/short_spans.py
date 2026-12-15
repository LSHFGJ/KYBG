"""Conservative open decks for the two surveyed Vikendi short crossings."""
import numpy as np

from forms import Mesh

NAME = 'SM_Dihorotok_Bridge_01_YHG'
BOUNDS = [-5.98, -11.58, -3.04, 5.98, 11.58, 4.61]
SITES = ((.8192, .5736, -.5736, .8192, 6985.61, 4893.10),
         (0., 1., -1., 0., 7028.90, 5086.39))
HEIGHTS = (27.79, 22.60)
END = 15.
EDGE = 3.25
THICKNESS = .25


def _site(parts):
    if len(parts) != 1 or parts[0].get('name') != NAME:
        return None
    try:
        frame = np.asarray(parts[0]['transform'], dtype=float)
        if frame.shape != (6,) or not np.isfinite(frame).all():
            return None
        return next((i for i, site in enumerate(SITES)
                     if np.allclose(frame, site, atol=.025, rtol=0)), None)
    except (KeyError, ValueError, TypeError):
        return None


def matches(slug, parts):
    return slug == 'vikendi' and _site(parts) is not None


def _sample(mesh, field, point, *, raw):
    x, z = point
    east, _, south = mesh.world([(x, 0., z)])[0]
    return float(field.sample(east, south, raw=raw))


def _road(mesh, field, point, *, bounds):
    road = _sample(mesh, field, point, raw=True)
    ground = _sample(mesh, field, point, raw=False)
    if not np.isfinite([road, ground]).all() or abs(road-ground) > .25:
        return None
    if not bounds[0] <= road <= bounds[1]:
        return None
    return road


def _banks(mesh, field, bounds):
    banks = []
    for z in (-END, END):
        values = []
        for x in (-EDGE, 0., EDGE):
            road = _road(mesh, field, (x, z), bounds=bounds)
            if road is None:
                return None
            values.append(road)
        banks.append(values)
    if np.ptp(banks) > 1.5:
        return None
    return banks


def _clear(mesh, field, banks):
    for z in np.linspace(-END, END, 31):
        for i, x in enumerate((-EDGE, 0., EDGE)):
            ground = _sample(mesh, field, (x, z), raw=False)
            deck = np.interp(z, (-END, END), (banks[0][i], banks[1][i]))
            if not np.isfinite(ground) or ground > deck + .2:
                return False
    center = _sample(mesh, field, (0., 0.), raw=False)
    return min(banks[0][1], banks[1][1]) - center >= 2.0


def _anchors(mesh, field, bounds):
    banks = _banks(mesh, field, bounds)
    if banks is None or not _clear(mesh, field, banks):
        return None
    return banks


def _deck(mesh, banks):
    widths = (-EDGE, 0., EDGE)
    for i, (left, right) in enumerate(zip(widths, widths[1:])):
        lo, hi = banks[0], banks[1]
        y = mesh.origin[1]
        mesh.panel([(left, lo[i]-y-THICKNESS, -END),
                    (right, lo[i+1]-y-THICKNESS, -END),
                    (right, hi[i+1]-y-THICKNESS, END),
                    (left, hi[i]-y-THICKNESS, END)], THICKNESS, role='deck')


def _edges(mesh, banks):
    for i, x in ((0, -EDGE), (2, EDGE)):
        heights = [np.interp(z, (-END, END), (banks[0][i], banks[1][i]))
                   - mesh.origin[1] - THICKNESS for z in (-9., 9.)]
        mesh.beam((x, heights[0], -9.), (x, heights[1], 9.), .12)


def build(parts, old, field):
    site = _site(parts)
    if site is None or not old or field is None:
        return None
    try:
        part = parts[0]
        if (abs(float(part['origin_height_m']) - HEIGHTS[site]) > .03 or
                not np.allclose(part['local_bounds_m'], BOUNDS, atol=.03, rtol=0)):
            return None
        mesh = Mesh(part)
        bounds = (mesh.origin[1] + BOUNDS[2], mesh.origin[1] + BOUNDS[5])
        banks = _anchors(mesh, field, bounds)
        if banks is None:
            return None
        _deck(mesh, banks)
        _edges(mesh, banks)
        return {name: mesh.faces(name) for name in mesh.layers}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

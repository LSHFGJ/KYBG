"""Conservative deck repair for the surveyed Vikendi road crossing."""
import numpy as np

from forms import Mesh

NAME = 'SM_DO_Bridge_for_small_road_A_01'
SITES = ((.8806, .4739, -.4739, .8806, 2406.23, 6424.28),
         (-.8806, -.4739, .4739, -.8806, 2417.09, 6404.10))
BOUNDS = (-6.45, -11.47, 0., 6.45, 7.4, 25.87)
# The source halves meet within two centimetres; overlap to avoid a visible slit.
SEAM = -11.51
BANK = 9.55
HALF_WIDTH = 4.0
SEAM_HEIGHT = 46.85
THICKNESS = .2


def _site(parts):
    if len(parts) != 1 or parts[0].get('name') != NAME:
        return None
    try:
        transform = np.asarray(parts[0]['transform'], dtype=float)
        if transform.shape != (6,) or not np.isfinite(transform).all():
            return None
        return next((i for i, site in enumerate(SITES)
                     if np.allclose(transform, site, atol=.025, rtol=0)), None)
    except (KeyError, TypeError, ValueError):
        return None


def matches(slug, parts):
    return slug == 'vikendi' and _site(parts) is not None


def _height(mesh, field, x, *, z, raw):
    east, _, south = mesh.world([(x, 0., z)])[0]
    return float(field.sample(east, south, raw=raw))


def _road(mesh, field):
    values = []
    for x in (-HALF_WIDTH, 0., HALF_WIDTH):
        raw = _height(mesh, field, x, z=BANK, raw=True)
        ground = _height(mesh, field, x, z=BANK, raw=False)
        if not np.isfinite([raw, ground]).all() or abs(raw-ground) > .25:
            return None
        if not 46.45 <= raw <= 47.05:
            return None
        values.append(raw)
    return values


def _clear(mesh, field, banks):
    for z in np.linspace(SEAM, BANK, 15):
        for x in np.linspace(-HALF_WIDTH, HALF_WIDTH, 5):
            bank = np.interp(x, (-HALF_WIDTH, 0., HALF_WIDTH), banks)
            ground = _height(mesh, field, x, z=z, raw=False)
            deck = np.interp(z, (SEAM, BANK), (SEAM_HEIGHT, bank))
            if not np.isfinite(ground) or ground > deck + .12:
                return False
    return True


def _deck(mesh, banks):
    widths = (-HALF_WIDTH, 0., HALF_WIDTH)
    origin = mesh.origin[1]
    for i, (left, right) in enumerate(zip(widths, widths[1:])):
        mesh.panel([(left, SEAM_HEIGHT-origin-THICKNESS, SEAM),
                    (right, SEAM_HEIGHT-origin-THICKNESS, SEAM),
                    (right, banks[i+1]-origin-THICKNESS, BANK),
                    (left, banks[i]-origin-THICKNESS, BANK)], THICKNESS, role='deck')


def build(parts, old, field):
    if _site(parts) is None or not old or field is None:
        return None
    if set(old) - {'wall_0', 'roof_0'}:
        return None
    try:
        part = parts[0]
        if abs(float(part['origin_height_m']) - 22.44) > .03:
            return None
        if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.03, rtol=0):
            return None
        mesh = Mesh(part)
        banks = _road(mesh, field)
        if banks is None or not _clear(mesh, field, banks):
            return None
        _deck(mesh, banks)
        return {name: mesh.faces(name) for name in mesh.layers}
    except (KeyError, TypeError, ValueError, OverflowError):
        return None

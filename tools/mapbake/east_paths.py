"""Open the surveyed Rondo northern bridge while retaining its road profile."""
import numpy as np
from forms import Mesh

BODY = 'SM_NE_Town_Bridge_L_02'
END = 'SM_RO_Town_Bridge_L_04'
SITE = (
    (BODY, (-1.147, .803, -.803, -1.147, 4413.28, 1679.31), 8.7,
     (-3.64, -18.71, -13.01, 3.64, 18.73, .37)),
    (END, (-.522, -.745, .745, -.522, 4428.29, 1700.74), 9.11,
     (-36.15, -5.41, -10.01, .31, 5.41, .48)),
    (END, (.522, .745, .745, -.522, 4398.29, 1657.9), 9.11,
     (-36.15, -5.41, -10.01, .31, 5.41, .48)),
)
ORIGIN = np.array([4413.28, 1679.31])
AXIS = np.array([-.803, -1.147]) / np.hypot(.803, 1.147)
SIDE = np.array([AXIS[1], -AXIS[0]])
WIDTH = 4.0
DEPTH = .3


def _ordered(parts):
    if len(parts) != len(SITE):
        return None
    remaining = list(parts)
    try:
        for name, frame, _, _ in SITE:
            found = next((p for p in remaining if p['name'] == name and
                          np.shape(p['transform']) == (6,) and
                          np.allclose(p['transform'], frame, atol=.025, rtol=0)), None)
            if found is None:
                return None
            remaining.remove(found)
        return True
    except (KeyError, TypeError, ValueError):
        return None


def matches(slug, parts):
    return slug == 'rondo' and bool(_ordered(parts))


def _check_parts(parts):
    for name, frame, height, bounds in SITE:
        part = next(p for p in parts if p['name'] == name and
                    np.allclose(p['transform'], frame, atol=.025, rtol=0))
        if abs(float(part['origin_height_m']) - height) > .03:
            return False
        if not np.allclose(part['local_bounds_m'], bounds, atol=.03, rtol=0):
            return False
    return True


def _banks(field):
    result = []
    for sign in (-1, 1):
        values = []
        for offset in (-WIDTH, 0., WIDTH):
            point = ORIGIN + sign*62*AXIS + offset*SIDE
            ground = float(field.sample(*point))
            raw = float(field.sample(*point, raw=True))
            if not np.isfinite([ground, raw]).all() or abs(raw-ground) > .4 or not 7. < ground < 8.5:
                return None
            values.append(ground - .005)
        result.append(values)
    return result


def _clear(field):
    for station in (-58., -45., -30., -20., 0., 20., 30., 45., 58.):
        top = 9.07 if abs(station) <= 20 else 9.59
        for offset in (-WIDTH, 0., WIDTH):
            point = ORIGIN + station*AXIS + offset*SIDE
            ground = float(field.sample(*point))
            raw = float(field.sample(*point, raw=True))
            if not np.isfinite([ground, raw]).all() or ground > top-.4 or (offset == 0. and abs(raw-top) > .65):
                return False
    return True


def _panels(mesh, rows):
    widths = (-WIDTH, 0., WIDTH)
    for (a, near), (b, far) in zip(rows, rows[1:]):
        for i in range(2):
            x, y = widths[i:i+2]
            mesh.panel([(x, near[i]-DEPTH, a), (y, near[i+1]-DEPTH, a),
                        (y, far[i+1]-DEPTH, b), (x, far[i]-DEPTH, b)],
                       DEPTH, role='deck')


def build(parts, old, field):
    if not matches('rondo', parts) or field is None:
        return None
    try:
        if not _check_parts(parts) or set(old) != {'wall_0', 'roof_0'}:
            return None
        if old['wall_0'].shape != (116, 3, 3) or old['roof_0'].shape != (6, 3, 3):
            return None
        banks = _banks(field)
        if banks is None or not _clear(field):
            return None
        mesh = Mesh({'transform': [*SIDE, *AXIS, *ORIGIN], 'origin_height_m': 0.})
        rows = [(-62., banks[0]), (-58., [9.59]*3), (-28., [9.59]*3),
                (-20., [9.07]*3), (20., [9.07]*3), (28., [9.59]*3),
                (58., [9.59]*3), (62., banks[1])]
        _panels(mesh, rows)
        return {'deck_0': mesh.faces('deck_0')}
    except (KeyError, TypeError, ValueError, OverflowError, StopIteration):
        return None

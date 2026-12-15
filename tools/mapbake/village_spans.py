"""Open the surveyed bridge west of the Rondo village."""
from collections import Counter

import numpy as np
import town_spans
from forms import Mesh

FRAME = (.966, .259, -.259, .966, 2263.09, 3821.73)
ENDS = ((.168, -.628, .628, .168, 2258.26, 3839.78),
        (-.168, .628, .628, .168, 2267.93, 3803.69))
HEIGHT = 1.09
END_HEIGHT = 1.37
INNER = 25.
OUTER = 43.
OLD_FRAME = (-.259, .966, -.966, -.259, 6516.47, 3560.65)
OLD_ENDS = ((-.168, .628, .647, .173, 6519.65, 3548.72),
            (.168, -.628, -.647, -.173, 6513.26, 3572.58))
# The approach outline includes a garden fence, landing steps and the
# adjacent junction. Terminate the ramp at the first unobstructed bank.
OLD_STATIONS = (-20., -16., 0., 16., 20., 24., 28., 32.)


def _old_match(parts):
    if Counter(p['name'] for p in parts) != Counter({town_spans.OLD: 1, town_spans.L04: 2}):
        return False
    body = next(p for p in parts if p['name'] == town_spans.OLD)
    frame = np.asarray(body['transform'], dtype=float)
    return (frame.shape == (6,) and np.isfinite(frame).all()
            and np.allclose(frame, OLD_FRAME, atol=.025, rtol=0)
            and town_spans._pair(parts, town_spans.L04, [np.asarray(e) for e in OLD_ENDS]))


def matches(slug, parts):
    if slug != 'rondo' or not parts or town_spans.matches(slug, parts):
        return False
    try:
        if _old_match(parts):
            return True
        if Counter(p['name'] for p in parts) != Counter({town_spans.L01: 2, town_spans.L04: 2}):
            return False
        frame = np.asarray(FRAME)
        return (town_spans._pair(parts, town_spans.L01,
                                 [frame, np.r_[-frame[:4], frame[4:]]])
                and town_spans._pair(parts, town_spans.L04,
                                     [np.asarray(end) for end in ENDS]))
    except (KeyError, TypeError, ValueError):
        return False


def build(parts, old, field):
    if not old or field is None or not matches('rondo', parts):
        return None
    try:
        if any(not np.isfinite(float(p['origin_height_m'])) for p in parts):
            return None
        if _old_match(parts):
            return _old_build(parts, field)
        site = (town_spans.L01, FRAME, HEIGHT, END_HEIGHT, INNER, OUTER)
        return town_spans._narrow_build(parts, field, site)
    except (KeyError, TypeError, ValueError, OverflowError):
        return None


def _consistent(station, ground, raw):
    if station == -20.:
        return np.max(abs(ground-2.1)) <= .2 and np.max(abs(raw-2.47)) <= .3
    if station in (-39., 32.):
        return np.max(abs(raw-ground)) <= .25 and np.max(abs(ground-2.47)) <= 1.8
    return abs(station) != 16. or abs(raw[1]-2.47) <= .2


def _old_level(station, ground, raw):
    if not np.isfinite([ground, raw]).all() or not _consistent(station, ground, raw):
        return None
    if station in (-39., -20., 32.):
        return ground
    return ground+.05 if station > 16 else [2.47]*3


def _old_sections(field, origin, axis):
    side = np.array([axis[1], -axis[0]])
    sections = []
    for station in (-39., *OLD_STATIONS):
        points = [origin + station*axis + z*side for z in (-3.5, 0., 3.5)]
        ground = np.array([field.sample(*p) for p in points], dtype=float)
        raw = np.array([field.sample(*p, raw=True) for p in points], dtype=float)
        values = _old_level(station, ground, raw)
        if values is None:
            return None
        if station in OLD_STATIONS:
            sections.append((station, values))
    return sections


def _old_clear(field, origin, axis, *, sections):
    side = np.array([axis[1], -axis[0]])
    for station in np.arange(OLD_STATIONS[0], OLD_STATIONS[-1], .5):
        heights = [np.interp(station, OLD_STATIONS, [s[1][j] for s in sections]) for j in range(3)]
        for offset in (-3.5, -1.75, 0., 1.75, 3.5):
            point = origin + station*axis + offset*side
            ground = float(field.sample(*point))
            if not np.isfinite(ground) or ground > np.interp(offset, (-3.5, 0., 3.5), heights)+.07:
                return False
    return True


def _old_build(parts, field):
    if any(not np.allclose(p['local_bounds_m'], town_spans.BOUNDS[p['name']], atol=.03, rtol=0)
           or abs(float(p['origin_height_m'])-(1.25 if p['name'] == town_spans.OLD else 1.99)) > .03
           for p in parts):
        return None
    origin = np.asarray(OLD_FRAME[4:])
    axis = np.asarray(OLD_FRAME[:2]); axis /= np.linalg.norm(axis)
    sections = _old_sections(field, origin, axis)
    if sections is None or not _old_clear(field, origin, axis, sections=sections):
        return None
    side = np.array([axis[1], -axis[0]])
    mesh = Mesh({'transform': [*side, *axis, *origin], 'origin_height_m': 0.})
    profile = town_spans.Profile(origin, axis, 16., 32., 2.47, 3.5, 1.8)
    town_spans._panels(mesh, profile, sections)
    return {'deck_0': mesh.faces('deck_0')}

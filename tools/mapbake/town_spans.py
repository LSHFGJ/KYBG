"""Open surveyed Rondo town bridges and connect their approaches."""
from collections import Counter, namedtuple

import numpy as np
from forms import Mesh

L01 = 'SM_RO_Town_Bridge_L_01'
L02 = 'SM_RO_Town_Bridge_L_02'
L03 = 'SM_RO_Town_Bridge_L_03'
L04 = 'SM_RO_Town_Bridge_L_04'
OLD = 'SM_RO_HS_Old_Bridge_M_01'
BOUNDS = {L01: [-3.64, -.95, -5.28, 3.64, 18.95, 8.89],
          L02: [-9.2, 18.59, -5.28, 9.2, 23.33, 2.06],
          L03: [-36.15, -13.06, -10.01, .31, 13.06, .48],
          L04: [-36.15, -5.41, -10.01, .31, 5.41, .48],
          OLD: [-12.84, -3.92, -5.17, 12.84, 3.92, 5.17]}
# Each entry records the paired L01 frame and the two L03 approach frames.
SITES = (
    ((.906, -.423, .423, .906, 6673.18, 3560.72), 3.57,
     ((-.275, -.589, -.589, .275, 6683.03, 3581.84),
      (.275, .589, .589, -.275, 6663.34, 3539.61))),
    ((.087, -.996, .996, .087, 6369.89, 2654.03), 8.57,
     ((-.647, -.057, -.057, .647, 6393.09, 2656.06),
      (.647, .057, .057, -.647, 6346.68, 2652.0))),
)
HALF_WIDTH = 3.64
DECK_DEPTH = .30
INNER = 35.
OUTER = 50.
ROAD_TOLERANCE = .20
MAX_RAMP_DELTA = 1.8
WIDE_RAMP_DELTA = 2.1
RAMP_CLEARANCE = .2
NARROW_WIDTH = 3.5
BANK_OVERLAP_M = .005
Profile = namedtuple('Profile', 'origin axis inner outer deck width max_delta')
# Reviewed: body frame, body height, L04 frames, L04 height, inner and outer stations.
NARROW_SITES = (
    (L01, (.866, .5, -.5, .866, 3028.64, 3247.41), 1.21,
     ((-.325, .563, -.563, -.325, 3037.98, 3231.22),
      (.325, -.563, -.563, -.325, 3019.3, 3263.58)), 1.49, 30., 45.),
    (OLD, (1.1, 0., 0., 1., 7885.59, 2571.82), 4.59,
     ((.715, 0., 0., -.67, 7872.01, 2571.83),
      (-.715, 0., 0., .67, 7899.18, 2571.83)), 5.33, 20., 35.),
)


def _narrow_site(parts):
    try:
        names = Counter(p['name'] for p in parts)
        for name, frame, height, ends, end_height, inner, outer in NARROW_SITES:
            if names != Counter({name: 2 if name == L01 else 1, L04: 2}):
                continue
            a = np.asarray(frame)
            body = [p for p in parts if p['name'] == name]
            valid = (_pair(parts, name, [a, np.r_[-a[:4], a[4:]]]) if name == L01
                     else np.allclose(body[0]['transform'], a, atol=.025, rtol=0))
            if valid and _pair(parts, L04, [np.asarray(t) for t in ends]):
                return name, frame, height, end_height, inner, outer
    except (KeyError, TypeError, ValueError):
        pass
    return None


def _site(parts):
    try:
        if Counter(p['name'] for p in parts) != Counter({L01: 2, L02: 2, L03: 2}):
            return None
        for frame, height, ends in SITES:
            a = np.asarray(frame)
            expected = {L01: [a, np.r_[-a[:4], a[4:]]],
                        L02: [a, np.r_[-a[:4], a[4:]]],
                        L03: [np.asarray(t) for t in ends]}
            if all(_pair(parts, name, frames) for name, frames in expected.items()):
                return frame, height
    except (KeyError, TypeError, ValueError):
        pass
    return None


def _pair(parts, name, expected):
    actual = [np.asarray(p['transform'], dtype=float) for p in parts if p['name'] == name]
    if any(t.shape != (6,) or not np.isfinite(t).all() for t in actual):
        return False
    return any(all(np.allclose(actual[i], expected[j], atol=.025, rtol=0)
                   for i, j in enumerate(order)) for order in ((0, 1), (1, 0)))


def matches(slug, parts):
    return (slug == 'rondo' and bool(parts)
            and (_site(parts) is not None or _narrow_site(parts) is not None))


def _levels(field, frame, height):
    axis = np.asarray(frame[2:4], dtype=float)
    axis /= np.linalg.norm(axis)
    origin = np.asarray(frame[4:6], dtype=float)
    deck = height + .47  # L03 tops differ by 2 cm; use their midpoint.
    banks = []
    for sign in (-1, 1):
        inner = origin + sign * INNER * axis
        outer = origin + sign * OUTER * axis
        road = float(field.sample(*inner, raw=True))
        ground = float(field.sample(*outer))
        raw = float(field.sample(*outer, raw=True))
        if (not np.isfinite([road, ground, raw]).all()
                or abs(road-deck) > ROAD_TOLERANCE
                or abs(raw-ground) > ROAD_TOLERANCE
                or abs(ground-deck) > MAX_RAMP_DELTA):
            return None
        banks.append(ground)
    return banks[0], deck, deck, deck, banks[1]


def _narrow_banks(field, profile):
    origin, axis, inner, outer, deck, width, max_delta = profile
    side = np.array([axis[1], -axis[0]])
    banks = []
    for sign in (-1, 1):
        road = field.sample(*(origin + sign*inner*axis), raw=True)
        if not np.isfinite(road) or abs(road-deck) > ROAD_TOLERANCE:
            return None
        bank = []
        for offset in (-width, 0., width):
            point = origin + sign*outer*axis + offset*side
            ground = float(field.sample(*point))
            raw = float(field.sample(*point, raw=True))
            if (not np.isfinite([ground, raw]).all() or abs(raw-ground) > .25
                    or abs(ground-deck) > max_delta):
                return None
            bank.append(ground)
        banks.append(bank)
    return banks


def _narrow_clear(field, profile, banks):
    origin, axis, inner, outer, deck, width, _ = profile
    side = np.array([axis[1], -axis[0]])
    stations = (-outer, -inner, 0., inner, outer)
    for station in np.linspace(-outer, outer, int(outer*.8)+1):
        for index, offset in enumerate((-width, 0., width)):
            level = np.interp(station, stations,
                              [banks[0][index], deck, deck, deck, banks[1][index]])
            point = origin + station*axis + offset*side
            ground = field.sample(*point)
            if not np.isfinite(ground) or ground > level + .1:
                return False
    return True


def _narrow_build(parts, field, site):
    name, frame, height, end_height, inner, outer = site
    if any(not np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.03, rtol=0)
           or abs(float(p['origin_height_m']) - (end_height if p['name'] == L04 else height)) > .03
           for p in parts):
        return None
    axis = np.asarray(frame[2:4] if name == L01 else frame[:2], dtype=float)
    axis /= np.linalg.norm(axis)
    origin = np.asarray(frame[4:])
    deck = end_height + .48
    profile = Profile(origin, axis, inner, outer, deck, NARROW_WIDTH, MAX_RAMP_DELTA)
    banks = _narrow_banks(field, profile)
    if banks is None or not _narrow_clear(field, profile, banks):
        return None
    side = np.array([axis[1], -axis[0]])
    mesh = Mesh({'transform': [*side, *axis, *origin], 'origin_height_m': 0.})
    _narrow_panels(mesh, profile, banks)
    return {'deck_0': mesh.faces('deck_0')}


def _narrow_panels(mesh, profile, banks):
    inner, outer, deck = profile.inner, profile.outer, profile.deck
    # Meet the measured bank at the outer edge. Clear the interpolated
    # terrain triangle just inside that contact, keeping the flat span level.
    first = [np.asarray(end) + (deck - np.asarray(end))/(outer-inner) + .05 for end in banks]
    end = outer + BANK_OVERLAP_M
    sections = [(-end, banks[0]), (1-outer, first[0]), (-inner, [deck]*3), (0., [deck]*3),
                (inner, [deck]*3), (outer-1, first[1]), (end, banks[1])]
    _panels(mesh, profile, sections)


def _panels(mesh, profile, sections):
    widths = (-profile.width, 0., profile.width)
    for index, (left, right) in enumerate(zip(widths, widths[1:])):
        for (a, near), (b, far) in zip(sections, sections[1:]):
            mesh.panel([(left, near[index]-DECK_DEPTH, a),
                        (right, near[index+1]-DECK_DEPTH, a),
                        (right, far[index+1]-DECK_DEPTH, b),
                        (left, far[index]-DECK_DEPTH, b)],
                       DECK_DEPTH, role='deck')


def _wide_sections(field, profile, banks):
    origin, axis, inner, outer, deck, width, max_delta = profile
    side = np.array([axis[1], -axis[0]])
    middle = (inner + outer) / 2
    ends = []
    for sign, bank in zip((-1, 1), banks):
        values = []
        for offset, end in zip((-width, 0., width), bank):
            point = origin + sign*middle*axis + offset*side
            terrain = float(field.sample(*point))
            if not np.isfinite(terrain) or terrain - deck > max_delta:
                return None
            values.append(max((end + deck)/2, terrain + RAMP_CLEARANCE))
        ends.append(values)
    return [(-outer, banks[0]), (-middle, ends[0]), (-inner, [deck]*3),
            (0., [deck]*3), (inner, [deck]*3), (middle, ends[1]), (outer, banks[1])]


def _wide_build(parts, field, site):
    frame, height = site
    if any(not np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.03, rtol=0)
           or abs(float(p['origin_height_m'])-height) > .03 for p in parts):
        return None
    levels = _levels(field, frame, height)
    if levels is None:
        return None
    axis = np.asarray(frame[2:4], dtype=float)
    axis /= np.linalg.norm(axis)
    profile = Profile(np.asarray(frame[4:]), axis, INNER, OUTER, height+.47,
                      HALF_WIDTH, WIDE_RAMP_DELTA)
    banks = _narrow_banks(field, profile)
    if banks is None:
        return None
    sections = _wide_sections(field, profile, banks)
    if sections is None:
        return None
    side = np.array([axis[1], -axis[0]])
    template = {'transform': [*side, *axis, *frame[4:6]], 'origin_height_m': 0.}
    mesh = Mesh(template)
    _panels(mesh, profile, sections)
    return {'deck_0': mesh.faces('deck_0')}


def build(parts, old, field):
    if not parts or not old or field is None:
        return None
    try:
        narrow = _narrow_site(parts)
        if narrow is not None:
            return _narrow_build(parts, field, narrow)
        site = _site(parts)
        if site is not None:
            return _wide_build(parts, field, site)
    except (KeyError, TypeError, ValueError, OverflowError):
        pass
    return None

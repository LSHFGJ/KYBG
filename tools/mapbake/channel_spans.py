"""Join paired Rondo approaches where the source elevations meet both banks."""
from collections import Counter
from dataclasses import dataclass

import numpy as np

from east_paths import BODY as LOW
from forms import Mesh
from town_spans import BOUNDS, DECK_DEPTH, L01, L02, L03, L04, OLD, Profile, _panels


# Centre piece, approach type, expected number of each part, half length,
# nominal approach rise over the centre pivot.
@dataclass(frozen=True)
class Layout:
    body: str
    end: str
    counts: Counter
    half: float
    rise: float


LAYOUTS = (
    Layout(L01, L04, Counter({L01: 2, L04: 2}), 18.69, .28),
    Layout(L01, L03, Counter({L01: 2, L02: 2, L03: 2}), 23.30, -.01),
    Layout(OLD, L04, Counter({OLD: 1, L04: 2}), 12.35, .74),
    Layout(LOW, L04, Counter({LOW: 1, L04: 2}), 18.69, .32),
)
LIMITS = {**BOUNDS, LOW: [-3.64, -18.71, -13.01, 3.64, 18.73, .37]}
WIDTH = 3.45
OFFSETS = np.array([-WIDTH, 0., WIDTH])
MAX_SLOPE = .30
MAX_RISE = 2.


def _opposite(parts, layout, frame):
    if layout.body != L01:
        return True
    reverse = np.r_[-frame[:4], frame[4:]]
    for name in layout.counts:
        if name == layout.end:
            continue
        actual = [p["transform"] for p in parts if p["name"] == name]
        if not all(any(np.allclose(t, f, atol=.02, rtol=0) for t in actual)
                   for f in (frame, reverse)):
            return False
    return True


def _paired(frame, ends, layout):
    # Negative local x points outwards on each approach. The transverse
    # vector may be mirrored independently at either end.
    axis = frame[:2] if layout.body == OLD else frame[2:4]
    scale = np.linalg.norm(axis)
    sideways = frame[2:4] if layout.body == OLD else frame[:2]
    if not .98 < scale < 1.22 or not .98 < np.linalg.norm(sideways) < 1.22:
        return False
    offset = ends[:, 4:] - frame[4:]
    along = offset @ axis
    signs = np.sign(along)
    if signs[0] * signs[1] != -1:
        return False
    expected = signs[:, None] * axis
    return (np.allclose(offset, layout.half * expected, atol=.06, rtol=0)
            and np.allclose(ends[:, :2], -.65 * expected, atol=.005, rtol=0)
            and np.allclose(np.linalg.norm(ends[:, 2:4], axis=1),
                            .65*np.linalg.norm(sideways), atol=.025, rtol=0)
            and abs(sideways @ axis) < .006
            and np.max(abs(ends[:, 2:4] @ axis)) < .006)


def _layout(parts):
    names = Counter(p["name"] for p in parts)
    layout = next((v for v in LAYOUTS if names == v.counts), None)
    if not layout:
        return None
    frame = np.asarray(next(p["transform"] for p in parts if p["name"] == layout.body))
    ends = np.asarray([p["transform"] for p in parts if p["name"] == layout.end])
    if frame.shape != (6,) or ends.shape != (2, 6):
        return None
    if not _opposite(parts, layout, frame) or not _paired(frame, ends, layout):
        return None
    return layout, frame


def matches(slug, parts):
    return slug == "rondo" and len(parts) in (3, 4, 6) and _layout(parts) is not None


def _profile(parts, layout, frame):
    pivots = [p["origin_height_m"] for p in parts if p["name"] == layout.end]
    up = float(np.mean(pivots))
    for p in parts:
        expected = up if p["name"] == layout.end else up - layout.rise
        if not np.isclose(p["origin_height_m"], expected, atol=.045, rtol=0):
            return None
        if not np.allclose(p["local_bounds_m"], LIMITS[p["name"]], atol=.03, rtol=0):
            return None
    axis = frame[:2] if layout.body == OLD else frame[2:4]
    scale = np.linalg.norm(axis)
    return Profile(frame[4:], axis/scale, layout.half*scale,
                   (layout.half + 36.15*.65)*scale, up+.48, WIDTH, MAX_RISE)


def _terrain(profile, field, stations):
    side = np.array([profile.axis[1], -profile.axis[0]])
    line = profile.origin + stations[:, None]*profile.axis
    pts = line[:, None, :] + OFFSETS[None, :, None]*side
    ground = np.array([[field.sample(*pt) for pt in row] for row in pts])
    raw = np.array([field.sample(*point, raw=True) for point in line])
    return ground, raw


def _bank(profile, field, sign):
    # A single road-height hit can be a prop. Seek three consecutive samples
    # beyond the main span, then a low crossfall where raw and bare agree.
    distance = np.arange(np.ceil(profile.inner+1.), profile.outer+4.01)
    ground, raw = _terrain(profile, field, sign*distance)
    supported = abs(raw-profile.deck) <= .32
    runs = np.convolve(supported.astype(int), np.ones(3), mode="full")[:len(raw)]
    stable = ((np.maximum.accumulate(runs) >= 3) &
              (distance >= profile.inner+4.) & (abs(raw-ground[:, 1]) < .35) &
              (np.ptp(ground, axis=1) < .75) &
              (np.max(abs(ground-profile.deck), axis=1) < profile.max_delta))
    if not np.any(stable):
        return None
    # Stop at the bank. A long approach outline can extend through streets
    # or fences well beyond the water.
    # Prefer the first crest to another low point beyond a rise in the road.
    score = abs(ground[:, 1]-profile.deck) + .035*(distance-profile.inner)
    i = np.argmin(np.where(stable, score, np.inf))
    return distance[i], ground[i]


def _sloping_bank(profile, field, sign):
    # One raised or receding shore may lack a flat approach. Admit it only
    # when the opposite bank establishes the deck height independently.
    if _bank(profile, field, -sign) is None:
        return None
    distance = np.arange(np.ceil(profile.inner+4.), profile.outer+4.01)
    ground, raw = _terrain(profile, field, sign*distance)
    # Confirm several metres of the approach above the cross-channel opening.
    if np.count_nonzero(np.abs(raw-profile.deck) <= 1.25) < 3:
        return None
    offset = np.max(abs(ground-profile.deck), axis=1)
    clear = ((abs(raw-ground[:, 1]) < .4) & (np.ptp(ground, axis=1) < .78) &
             (offset < 3.4))
    if not clear.any():
        return None
    score = abs(ground[:, 1]-profile.deck) + .035*(distance-profile.inner)
    i = np.argmin(np.where(clear, score, np.inf))
    return distance[i], ground[i]


def _approach(profile, field, sign, *, centre):
    bank = _bank(profile, field, sign) or _sloping_bank(profile, field, sign)
    if bank is None:
        return None
    end, level = bank
    start = profile.inner - 4.
    stations = np.r_[0., start/2., np.arange(start, end-1., 1.), end-1., end]
    terrain, _ = _terrain(profile, field, sign*stations)
    run = min(end - profile.inner, max(4., np.max(abs(level-profile.deck))/.17))
    blend = ((stations-end+run)/run).clip(0., 1.)[:, None]
    rise = ((stations-start)/4.).clip(0., 1.)[:, None]
    deck = centre+(profile.deck-centre)*rise + blend*(level-profile.deck)
    if not np.isfinite(terrain).all() or np.max(terrain-deck) > .38:
        return None
    heights = np.maximum(deck, terrain+.065)
    heights[-1] = level
    slope = np.diff(heights, axis=0)/np.diff(stations)[:, None]
    if np.max(abs(slope)) > MAX_SLOPE:
        return None
    return list(zip(sign*stations, heights))


def _seat(mesh, field, bounds, *, top, depth):
    x0, z0, x1, z1 = bounds
    feet = mesh.world([(x, 0., z) for x in (x0, x1) for z in (z0, z1)])
    ground = np.array([field.sample(x, z) for x, _, z in feet])
    if not np.isfinite(ground).all() or top - ground.min() > depth:
        return False
    if ground.min() < top:
        mesh.box((x0, ground.min()-.08, z0), (x1, top, z1))
    return True


def _piers(mesh, profile, field):
    # The old bridge footprint has four 52 cm pads along each outer edge.
    # Keep the cross-channel opening clear up to the underside of the deck.
    scale = profile.inner / 12.35
    top = profile.deck - DECK_DEPTH + .05
    for side in (-1., 1.):
        x = side * 3.655
        for station in (-7.16, -3.355, 3.355, 7.16):
            a, b = (station-.26)*scale, (station+.26)*scale
            if not _seat(mesh, field, (x-.26, a, x+.26, b), top=top, depth=6.1):
                return False
        edge = side * 3.605
        mesh.box((edge-.31, top-.32, -7.42*scale), (edge+.31, top-.03, 7.42*scale))
    return True


def _supports(mesh, profile, field, *, layout):
    # The L04 end pieces have two 0.62 m side strips, placed at 65% scale.
    if layout.end == L04:
        for sign in (-1., 1.):
            z = sign*(profile.inner+.4)
            for x in (-3.25, 3.25):
                bounds = x-.20, z-.4, x+.20, z+.4
                _seat(mesh, field, bounds, top=profile.deck-.24, depth=10.)
    if layout.body == OLD:
        return _piers(mesh, profile, field)
    return True


def _centre(parts, layout, profile):
    centre = profile.deck
    if layout.body == LOW:
        centre = next(p["origin_height_m"] for p in parts if p["name"] == LOW) + .37
    return centre


def build(parts, old, field):
    fitted = _layout(parts)
    if not fitted or not old:
        return None
    layout, frame = fitted
    profile = _profile(parts, layout, frame)
    if not profile:
        return None
    centre = _centre(parts, layout, profile)
    left, right = [_approach(profile, field, s, centre=centre) for s in (-1., 1.)]
    if not left or not right:
        return None
    side = [profile.axis[1], -profile.axis[0]]
    mesh = Mesh({"transform": [*side, *profile.axis, *profile.origin], "origin_height_m": 0.})
    _panels(mesh, profile, [*left[:0:-1], *right])
    if not _supports(mesh, profile, field, layout=layout):
        return None
    return {layer: mesh.faces(layer) for layer in mesh.layers}

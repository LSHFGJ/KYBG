"""Open crossings for the surveyed Vikendi DP bridge placements."""
import math

import numpy as np

from forms import Mesh
from pitched import _clean, _clip

NAME = 'SM_VS7_DP_Bridge_01'
ITEM = 'SM_VK_HS_ItemSpot_Floor_01'
MIXED_SITE = (5567.77, 7021.28)
ITEM_SITE = (5553.84, 7022.48)
BOUNDS = [-19.11, -3.36, -8.41, 19.11, 3.36, 6.41]
SITES = [(1880.68, 3505.39), (5722.66, 7044.10),
         (2147.14, 6309.89), (2203.73, 6389.67), (5979.75, 6716.76)]
APPROACH = 23.0
DEPTH = .6
EDGE_BAND = .12


def matches(slug, parts):
    if slug != 'vikendi':
        return False
    if len(parts) == 2:
        return _mixed(parts)
    if len(parts) != 1 or parts[0].get('name') != NAME:
        return False
    try:
        t = np.asarray(parts[0]['transform'], dtype=float)
        if t.shape != (6,) or not np.isfinite(t).all():
            return False
        a, b, c, d = t[:4]
        rigid = _rigid(a, b, (c, d))
        return bool(rigid and any(np.linalg.norm(t[4:]-site) < .15 for site in SITES))
    except (TypeError, ValueError, KeyError):
        return False


def _mixed(parts):
    try:
        bridge = next(p for p in parts if p['name'] == NAME)
        item = next(p for p in parts if p['name'] == ITEM)
        return (np.allclose(bridge['transform'], [1, 0, 0, 1, *MIXED_SITE], atol=.02)
                and np.allclose(item['transform'], [2.2755, 0, 0, 2.2755, *ITEM_SITE], atol=.02))
    except (StopIteration, KeyError, TypeError, ValueError):
        return False


def _rigid(a, b, pair):
    c, d = pair
    return (abs(a*a+b*b-1) < .01 and abs(c*c+d*d-1) < .01
            and abs(a*c+b*d) < .01 and a*d-b*c > .99)


def _split(faces, distance):
    cut = (distance.min(1) < 0) & (distance.max(1) > 0)
    if not cut.any():
        return faces
    return np.concatenate([faces[~cut], _clip(faces[cut], distance[cut]),
                           _clip(faces[cut], -distance[cut])])


def clear_approaches(layers, horizons, reports):
    if "rock_0" not in layers:
        return
    for (_, fresh), note in zip(horizons, reports, strict=True):
        if note["kind"] == "snow_span":
            layers["rock_0"] = clear_rocks(layers["rock_0"], fresh["deck_0"])


def clear_rocks(rocks, deck):
    """Constrain inferred boulder elevations to the underside of the placed span."""
    # The first panel triangle follows the long edge and the far short edge.
    a, b, c = deck[0].astype(float)
    edges = np.array([b-a, c-b])
    basis = np.linalg.inv(edges[:, ::2])
    length = np.linalg.norm(edges[:, ::2], axis=1)

    def to_panel(v):
        return (v[:, :, ::2] - a[::2]) @ basis

    uv = to_panel(rocks)
    near = ((uv.max(1) > 0) & (uv.min(1) < 1)).all(1)
    near &= rocks[:, :, 1].max(1) > deck[:, :, 1].min()
    if not near.any():
        return rocks
    pieces = rocks[near].astype(float)
    # Split through both rails and leave a narrow transition to the outside.
    for axis, band in enumerate(EDGE_BAND/length):
        for edge in (0, band, 1-band, 1):
            pieces = _split(pieces, to_panel(pieces)[:, :, axis] - edge)
    uv = to_panel(pieces)
    ceiling = a[1] + uv @ edges[:, 1]
    inside = (np.minimum(uv, 1-uv) * length).min(axis=2) >= EDGE_BAND/2
    y = pieces[:, :, 1]
    y[inside] = np.minimum(y, ceiling)[inside]
    return np.concatenate([rocks[~near], _clean(pieces)])


def _sample(mesh, field, x, *, raw):
    east, _, south = mesh.world([[x, 0, 0]])[0]
    return float(field.sample(east, south, raw=raw))


def _approach(mesh, field, x):
    surface = _sample(mesh, field, x, raw=True)
    ground = _sample(mesh, field, x, raw=False)
    if not math.isfinite(surface) or not math.isfinite(ground) or abs(surface-ground) > 1:
        raise ValueError('bridge approach surface is ambiguous')
    return surface - mesh.origin[1]


def _deck(mesh, lo, hi):
    # The two approach samples are outside the 38.22 m source footprint.
    slope = (hi-lo) / (2*APPROACH)
    def height(x):
        return (lo+hi)/2 + slope*x
    left, right, width = -19.11, 19.11, 3.36
    mesh.panel([(left, height(left)-DEPTH, -width),
                (right, height(right)-DEPTH, -width),
                (right, height(right)-DEPTH, width),
                (left, height(left)-DEPTH, width)], DEPTH, role='deck')
    for z in (-width+.15, width-.15):
        mesh.beam((left, height(left)+1, z), (right, height(right)+1, z), .15)
        for x in np.linspace(left, right, 9):
            mesh.beam((x, height(x), z), (x, height(x)+1, z), .14)
    return height(0)


def _item_floor(parts):
    item = next(p for p in parts if p['name'] == ITEM)
    if not np.allclose(item['local_bounds_m'], [-3, -3, -1.9, 3, 3.01, .1], atol=.03):
        raise ValueError('unexpected item dimensions')
    floor = Mesh(item)
    x, z, low, right, front, top = item['local_bounds_m']
    floor.box((x, low, z), (right, top, front))
    return floor.faces('wall_0')


def _place_deck(mesh, field, *, gazebo):
    hi = _approach(mesh, field, APPROACH)
    if gazebo:
        # West approach is obscured by the gazebo; its source pivot is 37.59 m.
        ratio = (APPROACH - 19.11) / (2 * APPROACH)
        lo = (37.59 - mesh.origin[1] - ratio * hi) / (1 - ratio)
    else:
        lo = _approach(mesh, field, -APPROACH)
    if abs(hi-lo) > 4 or max(lo, hi) > BOUNDS[5] or min(lo, hi) < BOUNDS[2]:
        raise ValueError('bridge approach elevations out of range')
    return _deck(mesh, lo, hi)


def build(parts, old, field):
    if not matches('vikendi', parts) or not old:
        raise ValueError('unsupported bridge group')
    part = next(p for p in parts if p['name'] == NAME)
    if not np.allclose(part['local_bounds_m'], BOUNDS, atol=.03):
        raise ValueError('unexpected bridge dimensions')
    mesh = Mesh(part)
    mid = _place_deck(mesh, field, gazebo=len(parts) == 2)
    ground = _sample(mesh, field, 0, raw=False)-mesh.origin[1]
    if math.isfinite(ground) and mid-DEPTH-ground > 1:
        mesh.box((-.7, ground, -2.5), (.7, mid-DEPTH, 2.5))
    result = {name: mesh.faces(name) for name in mesh.layers}
    if len(parts) == 2:
        result['wall_0'] = np.concatenate([result['wall_0'], _item_floor(parts)])
    return result

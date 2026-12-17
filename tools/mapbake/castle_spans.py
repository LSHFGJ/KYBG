"""Restore the surveyed Vikendi castle crossing as an open bridge."""
import numpy as np

from shapely import union_all
from shapely.geometry import MultiPoint, Polygon

from forms import Mesh, prism

A = 'SM_VK_Castle_Bridge_A01'
B = 'SM_VK_Castle_Bridge_A02'
SITES = [(A, [.0523, .9986, -.9986, .0523, 1592.33, 2773.53]),
         (A, [-.0523, -.9986, .9986, -.0523, 1588.07, 2692.09]),
         (B, [.061, 1.1634, -.9986, .0523, 1590.2, 2732.8]),
         (B, [.061, 1.1634, -.9986, .0523, 1588.21, 2694.77]),
         (B, [.061, 1.1634, -.9986, .0523, 1592.19, 2770.85])]
BOUNDS = {A: [16.35, -12.06, -23.6, 45.05, 12.06, 2.85],
          B: [-16.35, -14.39, -23.6, 16.35, 14.39, 2.85]}


def matches(slug, parts):
    if slug != 'vikendi' or len(parts) != len(SITES):
        return False
    remaining = list(SITES)
    try:
        for part in parts:
            t = np.asarray(part['transform'], dtype=float)
            found = next((i for i, (name, ref) in enumerate(remaining)
                          if part['name'] == name and t.shape == (6,)
                          and np.allclose(t, ref, atol=.005, rtol=0)), None)
            if found is None:
                return False
            remaining.pop(found)
    except (KeyError, TypeError, ValueError):
        return False
    return True


# Two trucks and a forklift meet the deck at 34.22–34.28 m. At 34.40 m
# the only surviving cross sections are the parapets, 8.7 m off centre.
DECK_TOP = 34.24
DEPTH = .60
DECK_BOTTOM = DECK_TOP - DEPTH
PIER_SECTION = 27.5
EDGE_OFFSET = 8.82
OUTER_EDGE = 9.72
SEAM = .06  # Close survey rounding gaps between adjacent outline edges.


def _pier(part, field):
    section = next(s for s in part['sections'] if abs(s['height_m']-PIER_SECTION) < .03)
    points = np.asarray(section['segments'], dtype=float).reshape(-1, 2)
    plan = MultiPoint(points).convex_hull.simplify(.08)
    if not 220. < plan.area < 450.:
        raise ValueError('unknown pier section')
    samples = list(plan.exterior.coords) + [plan.centroid.coords[0]]
    ground = np.array([field.sample(e, s, raw=False) for e, s in samples])
    if not np.isfinite(ground).all() or ground.min() < 0 or ground.max() > 35.5:
        raise ValueError('ambiguous pier terrain')
    faces = prism(plan, bottom=float(ground.min())-.2, top=DECK_BOTTOM)
    # The deck underside already closes the pier at its top.
    return faces[~np.all(np.isclose(faces[:, :, 1], DECK_BOTTOM, atol=.001), axis=1)]


def _edges(part):
    mesh = Mesh(part)
    x, _, _, end, _, top = part['local_bounds_m']
    for side in (-1, 1):
        left, right = sorted((side*EDGE_OFFSET, side*OUTER_EDGE))
        mesh.box((x, .84-DEPTH, left), (end, top, right))
    return mesh.faces('wall_0')


def _landing(part, field, elevation):
    mesh = Mesh(part)
    # The last 4.5 metres cross the bank. The end of the stored span can
    # sit more than a metre above the terrain at the side of the lane.
    edge = part["local_bounds_m"][3]
    offsets = (-8.7, -5., 0., 5., 8.7)
    far = edge + 4.45
    points = mesh.world([(far, 0., s) for s in offsets])
    bank = np.array([field.sample(e, s, raw=False) for e, _, s in points])
    if not np.isfinite(bank).all() or np.max(abs(bank-elevation)) > .65:
        return mesh.faces("deck_0")
    thickness = 1.55
    base = mesh.origin[1]+thickness
    first = [(edge-.06, elevation-base, s) for s in offsets]
    last = [(far, h-base, s) for h, s in zip(bank, offsets)]
    for i in range(len(first)-1):
        mesh.panel([first[i], last[i], last[i+1], first[i+1]], thickness, role="deck")
    return mesh.faces("deck_0")


def deck(parts, field, *, elevation=DECK_TOP):
    # The cut through the central pier is narrower than the flared landings.
    plans = [Polygon(p['outlines'][0]) for p in parts]
    if not all(p.is_valid for p in plans):
        raise ValueError('invalid deck outline')
    plan = union_all(plans).buffer(SEAM, join_style='mitre').buffer(-SEAM, join_style='mitre')
    if plan.geom_type != 'Polygon' or len(plan.interiors):
        raise ValueError('discontinuous bridge deck')
    surface = prism(plan.simplify(.05), bottom=elevation-DEPTH, top=elevation)
    landings = [_landing(part, field, elevation) for part in parts if part["name"] == A]
    return np.concatenate([surface, *landings])


def build(parts, old, field):
    if not matches('vikendi', parts) or not old or field is None:
        return None
    try:
        if any(abs(p['origin_height_m']-33.4) > .02 or
               not np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.03, rtol=0)
               for p in parts):
            return None
        walls = [_pier(part, field) for part in parts]
        walls.extend(_edges(part) for part in parts)
        return {'wall_0': np.concatenate(walls), 'deck_0': deck(parts, field)}
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, StopIteration):
        return None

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


DECK_TOP = 36.25
DECK_BOTTOM = 35.65
PIER_SECTION = 27.5
EDGE_SECTION = 34.4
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
    x, _, _, end, _, _ = part['local_bounds_m']
    for side in (-1, 1):
        left, right = sorted((side*EDGE_OFFSET, side*OUTER_EDGE))
        mesh.box((x, EDGE_SECTION-mesh.origin[1], left), (end, DECK_BOTTOM-mesh.origin[1], right))
    return mesh.faces('wall_0')


def _deck(parts):
    # The cut through the central pier is narrower than the flared landings.
    plans = [Polygon(p['outlines'][0]) for p in parts]
    if not all(p.is_valid for p in plans):
        raise ValueError('invalid deck outline')
    plan = union_all(plans).buffer(SEAM, join_style='mitre').buffer(-SEAM, join_style='mitre')
    if plan.geom_type != 'Polygon' or len(plan.interiors):
        raise ValueError('discontinuous bridge deck')
    return prism(plan.simplify(.05), bottom=DECK_BOTTOM, top=DECK_TOP)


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
        return {'wall_0': np.concatenate(walls), 'deck_0': _deck(parts)}
    except (KeyError, ValueError, TypeError, AttributeError, IndexError, StopIteration):
        return None

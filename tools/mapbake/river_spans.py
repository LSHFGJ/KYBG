"""Rebuild reviewed CSBridge placements as decks, approaches and separate piers."""
from collections import Counter, defaultdict

import numpy as np

from forms import Mesh

SPAN = 'SM_NE_L_CSBridge_01'
END = 'SM_NE_L_CSBridge_01A'
EDGE = 'SM_NE_L_CSBridge_01B'
PIER = 'SM_NE_M_Bridge_Pilla'
WOOD = 'SM_DO_CoveredWoodStack'
BOUNDS = {
    SPAN: [-.01, -13.68, -3.01, 40., 13.68, .12],
    END: [-9.99, -13.68, -3.01, 0., 13.68, .12],
    EDGE: [-36.15, -13.68, -10.04, 0., 13.68, .12],
    PIER: [-2.21, -6.04, -18.26, 2.24, 6.04, -.68],
}
FAMILIES = {
    'rondo': (Counter({SPAN: 4, END: 1, EDGE: 1}), (3005.64, 7338.05)),
    'taego': (Counter({SPAN: 12, END: 5, PIER: 4}), (5356.11, 1738.52)),
}
EXTRA = {
    'rondo': [(Counter({SPAN: 8, WOOD: 1}), SPAN, (2793.97, 7450.96)),
              (Counter({END: 1, EDGE: 1}), END, (2644.02, 7530.95))],
    'taego': [(Counter({END: 1}), END, (5346.12, 1738.52))],
}
WEST_SPANS = ((2793.97, 7450.96), (2723.42, 7488.59), (2688.11, 7507.43),
              (2652.84, 7526.24), (2758.70, 7469.78), (2864.53, 7413.32),
              (2899.84, 7394.49), (2829.25, 7432.15))
DECK_THICKNESS = .75
EDGE_WIDTH = .7
JOINT_OVERLAP = .02
PIER_OVERLAP = .12


def _valid(part):
    try:
        t = np.asarray(part['transform'], dtype=float)
        if t.shape != (6,) or not np.isfinite(t).all():
            return False
        m = t[:4].reshape(2, 2)
        return bool(np.allclose(m @ m.T, np.diag([1., 1.]), atol=.05)
                    and abs(abs(np.linalg.det(m)) - 1.) < .05)
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    """Use names and placements only; exclude unrelated or changed families."""
    if slug not in FAMILIES or not parts:
        return False
    if not all(map(_valid, parts)):
        return False
    primary, anchor = FAMILIES[slug]
    candidates = [(primary, SPAN, anchor), *EXTRA[slug]]
    names = Counter(p.get('name') for p in parts)
    for expected, name, point in candidates:
        if names == expected and _has_anchor(parts, name, point):
            return _companions(parts, names)
    return False


def _companions(parts, names):
    if WOOD in names:
        return (_has_anchor(parts, WOOD, (2878.13, 7411.71))
                and all(_has_anchor(parts, SPAN, point) for point in WEST_SPANS))
    if names == Counter({END: 1, EDGE: 1}):
        return _has_anchor(parts, EDGE, (2644.02, 7530.95))
    return True


def _has_anchor(parts, name, point):
    return any(p['name'] == name and np.linalg.norm(np.asarray(p['transform'][4:]) - point) < .15
               for p in parts)


def _landing(part, mesh, field):
    # The projection identifies only the wing walls. Require a road-height
    # surface between them before continuing the deck onto the graded bank.
    left, back, _, _, front, peak = part['local_bounds_m']
    points = mesh.world([(x, peak, 0) for x in (-2., -12., -20.)])
    for east, road, south in points:
        surface = field.sample(east, south, raw=True)
        if not np.isfinite(surface) or abs(surface-road) > .4:
            raise ValueError('unexpected CSBridge approach surface')
    stations = (JOINT_OVERLAP, -20., -30., left)
    levels = [peak, peak]
    for x in stations[2:]:
        east, y, south = mesh.world([(x, 0., 0.)])[0]
        bank = field.sample(east, south)-y
        if not np.isfinite(bank) or abs(bank-peak) > 1.:
            raise ValueError('ambiguous CSBridge bank')
        levels.append(max(peak, bank+.08) if x > left else bank+.04)
    for i in range(1, len(stations)):
        a, b = stations[i-1:i+1]
        h, k = levels[i-1]-DECK_THICKNESS, levels[i]-DECK_THICKNESS
        near, far = back+EDGE_WIDTH, front-EDGE_WIDTH
        mesh.panel([(b, k, near), (a, h, near), (a, h, far), (b, k, far)],
                   DECK_THICKNESS, role='deck')


def _deck(part, mesh, field):
    left, back, low, right, front, top = part['local_bounds_m']
    if part['name'] != EDGE:
        mesh.box((left - JOINT_OVERLAP, top - DECK_THICKNESS, back),
                 (right + JOINT_OVERLAP, top, front), role='deck')
    elif field is not None:
        _landing(part, mesh, field)
    for z in (back, front - EDGE_WIDTH):
        mesh.box((left, low, z), (right, top, z + EDGE_WIDTH))


def _wood(part, field):
    expected = [-1.77, -1.56, -.02, 1.77, 1.56, 2.08]
    if not np.allclose(part['local_bounds_m'], expected, atol=.03):
        raise ValueError('unexpected wood stack dimensions')
    mesh = Mesh(part)
    low, top = part['local_bounds_m'][2], part['local_bounds_m'][5]
    mesh.footprint(part, top - low, top=top, role='wall')
    triangles = mesh.faces('wall_0')
    area = np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0],
                                   triangles[:, 2] - triangles[:, 0]), axis=1)
    triangles = triangles[area > 1e-5]
    if not len(triangles):
        raise ValueError('wood stack produced no geometry')
    return {'wall_0': triangles}


def build(parts, old, field):
    """Keep the wood stack independent from the carriageway."""
    if not old or not any(matches(slug, parts) for slug in FAMILIES):
        raise ValueError('unsupported bridge family')
    layers = defaultdict(list)
    for part in parts:
        name = part['name']
        if name == WOOD:
            for layer, faces in _wood(part, field).items():
                layers[layer].append(faces)
            continue
        if not np.allclose(part['local_bounds_m'], BOUNDS[name], atol=.03):
            raise ValueError('unexpected source dimensions')
        mesh = Mesh(part)
        if name == PIER:
            low, top = part['local_bounds_m'][2], part['local_bounds_m'][5]
            # Source pivots differ by 2 cm; bridge the remaining 7 cm seam.
            top += PIER_OVERLAP
            mesh.footprint(part, top - low, top=top, role='wall')
        else:
            _deck(part, mesh, field)
        for layer in mesh.layers:
            layers[layer].append(mesh.faces(layer))
    return {name: np.concatenate(tris).astype('<f4') for name, tris in layers.items()}

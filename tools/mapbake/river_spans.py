"""Rebuild two reviewed CSBridge families as decks and separate piers."""
from collections import Counter, defaultdict

import numpy as np

from forms import Mesh

SPAN = 'SM_NE_L_CSBridge_01'
END = 'SM_NE_L_CSBridge_01A'
EDGE = 'SM_NE_L_CSBridge_01B'
PIER = 'SM_NE_M_Bridge_Pilla'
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
    names, anchor = FAMILIES[slug]
    if Counter(p.get('name') for p in parts) != names or not all(map(_valid, parts)):
        return False
    return any(p['name'] == SPAN and np.linalg.norm(np.asarray(p['transform'][4:]) - anchor) < .15
               for p in parts)


def _deck(part, mesh):
    left, back, low, right, front, top = part['local_bounds_m']
    if part['name'] != EDGE:
        mesh.box((left - JOINT_OVERLAP, top - DECK_THICKNESS, back),
                 (right + JOINT_OVERLAP, top, front), role='deck')
    # The 01B source roof projection has side strips only; leave its centre open.
    for z in (back, front - EDGE_WIDTH):
        mesh.box((left, low, z), (right, top, z + EDGE_WIDTH))


def build(parts, old, field):
    """Replace the whole reviewed group; no field-derived geometry is needed."""
    if not old or not any(matches(slug, parts) for slug in FAMILIES):
        raise ValueError('unsupported bridge family')
    layers = defaultdict(list)
    for part in parts:
        name = part['name']
        if not np.allclose(part['local_bounds_m'], BOUNDS[name], atol=.03):
            raise ValueError('unexpected source dimensions')
        mesh = Mesh(part)
        if name == PIER:
            low, top = part['local_bounds_m'][2], part['local_bounds_m'][5]
            # Source pivots differ by 2 cm; bridge the remaining 7 cm seam.
            top += PIER_OVERLAP
            mesh.footprint(part, top - low, top=top, role='wall')
        else:
            _deck(part, mesh)
        for layer in mesh.layers:
            layers[layer].append(mesh.faces(layer))
    return {name: np.concatenate(tris).astype('<f4') for name, tris in layers.items()}

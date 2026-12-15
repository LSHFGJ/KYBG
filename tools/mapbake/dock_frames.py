"""Conservative open-frame replacements for reviewed dock crane groups."""
import math
from collections import defaultdict

import numpy as np

from forms import Mesh

HEAVEN = {'SM_Heaven_Crane_02', 'SM_Heaven_Crane_03'}
BASE = 'Savage_Dock_Crane_01_Base'
TOP = 'Savage_Dock_Crane_01_Top'
BOUNDS = {
    'SM_Heaven_Crane_02': [-1.87, -3.31, 1.31, 2.94, 15.37, 9.13],
    'SM_Heaven_Crane_03': [-1.87, -3.31, 1.59, 2.94, 15.22, 12.17],
    BASE: [-3.08, -7.74, -.03, 3.08, 7.74, 26.11],
    TOP: [-18.12, -3.28, 25.15, 4.94, 3.28, 43.19],
}


def _valid_transform(part):
    try:
        t = part['transform']
        if len(t) != 6 or not all(math.isfinite(x) for x in t):
            return False
        a, b, c, d = t[:4]
        return .8 < math.hypot(a, b) < 1.2 and .8 < math.hypot(c, d) < 1.2 and abs(a*d-b*c) > .6
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    if slug not in ('haven', 'deston') or not parts or not all(map(_valid_transform, parts)):
        return False
    names = [p.get('name') for p in parts]
    if len(names) == 1:
        return names[0] in (HEAVEN if slug == 'haven' else {'SM_Heaven_Crane_02'})
    if slug != 'haven' or len(names) != 2 or set(names) != {BASE, TOP}:
        return False
    return math.dist(parts[0]['transform'][4:], parts[1]['transform'][4:]) < .05


def _heaven(part, mesh):
    # Source roof projection puts the narrow boom at local z=2.8..14.6.
    _, _, low, _, end, top = part['local_bounds_m']
    mesh.box((-1.8, low, -1.3), (1.8, 3.1, 2.3))
    root, tip = 2.8, min(end-.6, 14.6)
    for x in (-.47, .17):
        mesh.beam((x, 3.1, 2.2), (x, 3.1, root), .18)
        mesh.beam((x, 3.1, root), (x, top-.3, tip), .18)
        mesh.beam((x, 3.1, root), (x, top-1.1, tip), .14)
    for i in range(1, 7):
        t = i/7
        z = root+(tip-root)*t
        y = 3.1+(top-.3-3.1)*t
        mesh.beam((-.47, y, z), (.17, y, z), .12)


def _dock_base(part, mesh):
    _, _, low, _, _, top = part['local_bounds_m']
    # Bottom cut shows four supports near x=±2, z=±6; the top roof
    # projects a central ring roughly 3 m across.
    for x in (-1, 1):
        for z in (-1, 1):
            mesh.beam((x*2.05, low, z*5.8), (x*1.05, top, z*1.05), .32)
        for y in (low+2, (low+top)/2, top-.2):
            t = (y-low)/(top-low)
            xx, zz = x*(2.05-t), 5.8-4.75*t
            mesh.beam((xx, y, -zz), (xx, y, zz), .22)


def _dock_top(part, mesh):
    x0, _, low, _, _, top = part['local_bounds_m']
    # The separate top rotates around its own pivot, independently of the base.
    for z in (-1.45, 1.45):
        mesh.beam((0, low+1, z), (x0+.3, top-.3, 0), .35)
    mesh.beam((0, low+1, 0), (x0+.3, top-2, 0), .3)
    for i in range(1, 6):
        t = i/6
        x = (x0+.3)*t
        mesh.beam((x, low+1+(top-low-3)*t, 0),
                  (x, low+1+(top-low-1.3)*t, 0), .16)


def _crane(part):
    expected = BOUNDS[part['name']]
    bounds = part['local_bounds_m']
    if len(bounds) != 6 or any(not math.isfinite(x) or abs(x-y) > .1 for x, y in zip(bounds, expected)):
        raise ValueError('unexpected crane dimensions')
    if not math.isfinite(part['origin_height_m']):
        raise ValueError('invalid height')
    mesh = Mesh(part)
    fn = _heaven if part['name'] in HEAVEN else _dock_base if part['name'] == BASE else _dock_top
    fn(part, mesh)
    return mesh


def build(parts):
    if not (matches('haven', parts) or matches('deston', parts)):
        raise ValueError('unsupported crane group')
    if len(parts) == 2 and abs(parts[0]['origin_height_m']-parts[1]['origin_height_m']) > .05:
        raise ValueError('crane components have different heights')
    layers = defaultdict(list)
    for part in parts:
        mesh = _crane(part)
        for layer in mesh.layers:
            layers[layer].append(mesh.faces(layer))
    return {name: np.concatenate(faces).astype('<f4') for name, faces in layers.items()}

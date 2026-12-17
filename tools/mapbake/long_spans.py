"""Reviewed Taego road bridges, retaining independent simplified vehicles."""
from collections import defaultdict

import numpy as np

from forms import Mesh

SPAN = 'SM_Tiger_Bridge_Big_02'
END = 'SM_Tiger_Bridge_Big_01_2'
TRACTOR = 'SM_Tiger_old_tractor'
BOUNDS = {
    SPAN: [0.9, -13.3, -7.11, 141.36, 13.3, 0.35],
    END: [-22.44, -13.3, -7.11, 1.09, 13.3, 1.39],
    TRACTOR: [-1.56, -2.4, -0.01, 1.56, 2.2, 3.22],
}
FAMILIES = (
    ((SPAN, (-.8136,.5814,-.5814,-.8136,1532.,3853.14),28.5),
     (TRACTOR, (.4301,-.9028,.9028,.4301,1476.75,3899.54),28.49),
     (END, (-.8868,.6338,-.5814,-.8136,1759.87,3690.28),28.5),
     (SPAN, (-.8136,.5814,-.5814,-.8136,1759.79,3690.34),28.5),
     (SPAN, (-.8136,.5814,-.5814,-.8136,1645.91,3771.75),28.5),
     (TRACTOR, (.7986,.5846,-.5941,.8038,1707.4,3736.49),28.62)),
    ((END, (.0493,.9988,-.9988,.0493,4283.11,2749.2),15.85),
     (SPAN, (.0493,.9988,-.9988,.0493,4283.11,2749.2),15.85),
     (TRACTOR, (.5223,.8527,-.8527,.5223,4278.51,2761.88),15.86),
     (SPAN, (.0493,.9988,-.9988,.0493,4290.02,2889.03),15.85)),
    ((END, (-.0493,-.9988,.9988,-.0493,4297.04,3031.01),15.85),),
    ((END, (.8136,-.5814,.5814,.8136,1416.35,3935.79),28.5),),
)
# Only these outer spans meet raised abutments. Interior seams remain level.
RAMP_START = ((1759.79, 3690.34), (4283.11, 2749.2))
RAMP_END = ((1532., 3853.14), (4290.02, 2889.03))
DECK_THICKNESS = .7
RAIL_WIDTH = .6
RAIL_HEIGHT = .9
RAMP_LENGTH = 2.
RAISE = 1.04
GROUND_STATION = -32.
GROUND_CLEARANCE = .05
GAP_EDGE = 12.4
# Pillar positions projected into the five reviewed main-span frames.
PIER_STATIONS = {
    (1532., 3853.14): (12.60, 65.10),
    (1759.79, 3690.34): (46.89, 93.89),
    (1645.91, 3771.75): (.80, 47.50, 100.01),
    (4283.11, 2749.2): (53.50, 92.50, 131.50),
    (4290.02, 2889.03): (30.49, 69.50, 108.50),
}
GIRDER_EDGES = ((-11.73, -10.88), (10.88, 11.73))
CROSS_BEAM_BOTTOM = -6.24
CROSS_BEAM_DEPTH = .8
CROSS_BEAM_HALF_WIDTH = .75


def _same(part, expected):
    name, transform, _ = expected
    try:
        actual = np.asarray(part['transform'], dtype=float)
        return (part['name'] == name and actual.shape == (6,)
                and np.isfinite(actual).all()
                and np.allclose(actual, transform, atol=.015, rtol=0))
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    if slug != 'taego' or not parts:
        return False
    for family in FAMILIES:
        if len(parts) == len(family) and all(
            sum(_same(p, expected) for p in parts) == 1 for expected in family
        ):
            return True
    return False


def _stations(part):
    left, _, _, right, _, top = part['local_bounds_m']
    if part['name'] == END:
        return [(left, top), (right, top)]
    point = np.asarray(part['transform'][4:])
    start = any(np.linalg.norm(point-p) < .1 for p in RAMP_START)
    end = any(np.linalg.norm(point-p) < .1 for p in RAMP_END)
    return [(left, top + (RAISE if start else 0)),
            (left + RAMP_LENGTH, top), (right - RAMP_LENGTH, top),
            (right, top + (RAISE if end else 0))]


def _bridge(part, mesh):
    _, back, _, _, front, _ = part['local_bounds_m']
    gap = part['name'] == END and abs(part['transform'][4] - 1416.35) < .1
    if gap:
        front = GAP_EDGE
    stations = _stations(part)
    for (a, h), (b, k) in zip(stations, stations[1:]):
        mesh.panel([(a,h-DECK_THICKNESS,back), (b,k-DECK_THICKNESS,back),
                    (b,k-DECK_THICKNESS,front), (a,h-DECK_THICKNESS,front)],
                   DECK_THICKNESS, role='deck')
        for edge in ((back,) if gap else (back, front-RAIL_WIDTH)):
            mesh.panel([(a,h,edge), (b,k,edge), (b,k,edge+RAIL_WIDTH),
                        (a,h,edge+RAIL_WIDTH)], RAIL_HEIGHT, role='wall')


def _understructure(part, mesh):
    left, _, low, right, _, top = part['local_bounds_m']
    for back, front in GIRDER_EDGES:
        mesh.box((left, low, back), (right, top-DECK_THICKNESS, front))
    point = np.asarray(part['transform'][4:])
    stations = next(value for key, value in PIER_STATIONS.items()
                    if np.linalg.norm(point - key) < .1)
    for x in stations:
        mesh.box((x-CROSS_BEAM_HALF_WIDTH, CROSS_BEAM_BOTTOM, GIRDER_EDGES[0][0]),
                 (x+CROSS_BEAM_HALF_WIDTH, CROSS_BEAM_BOTTOM+CROSS_BEAM_DEPTH,
                  GIRDER_EDGES[1][1]))


def _approach(part, mesh, field):
    left, back, _, _, front, top = part['local_bounds_m']
    if abs(part['transform'][4] - 1416.35) < .1:
        front = GAP_EDGE
    edges = (back, 0., front)
    points = mesh.world([(GROUND_STATION, 0., z) for z in edges])
    levels = []
    for east, _, south in points:
        height = field.sample(east, south)
        delta = part['origin_height_m'] + top - height
        if not np.isfinite(height) or not .3 < delta < 4.:
            raise ValueError('unexpected bridge approach terrain')
        levels.append(height - part['origin_height_m'] + GROUND_CLEARANCE)
    for i in range(2):
        z, Z = edges[i:i+2]
        h, H = levels[i:i+2]
        mesh.panel([(GROUND_STATION,h-DECK_THICKNESS,z),
                    (left,top-DECK_THICKNESS,z),
                    (left,top-DECK_THICKNESS,Z),
                    (GROUND_STATION,H-DECK_THICKNESS,Z)],
                   DECK_THICKNESS, role='deck')


def _tractor(part, mesh):
    left, back, low, right, front, top = part['local_bounds_m']
    mesh.footprint(part, .85, top=low+.85, role='wall')
    mesh.box((left*.65, low+.85, back*.45),
             (right*.65, top, front*.45), role='wall')


def _valid_part(part):
    expected = next(item for family in FAMILIES for item in family if _same(part, item))
    return (np.allclose(part['local_bounds_m'], BOUNDS[part['name']], atol=.03, rtol=0)
            and abs(part['origin_height_m'] - expected[2]) <= .05)


def _part_mesh(part, field):
    mesh = Mesh(part)
    if part['name'] == TRACTOR:
        _tractor(part, mesh)
        return mesh
    _bridge(part, mesh)
    if part['name'] == SPAN:
        _understructure(part, mesh)
    if part['name'] == END:
        try:
            _approach(part, mesh, field)
        except (ValueError, TypeError):
            return None
    return mesh


def build(parts, old, field):
    if not matches('taego', parts) or not old or field is None:
        return None
    if not all(_valid_part(part) for part in parts):
        return None
    meshes = [_part_mesh(part, field) for part in parts]
    if any(mesh is None for mesh in meshes):
        return None
    layers = defaultdict(list)
    for mesh in meshes:
        for layer in mesh.layers:
            layers[layer].append(mesh.faces(layer))
    return {name: np.concatenate(faces).astype('<f4') for name, faces in layers.items()}

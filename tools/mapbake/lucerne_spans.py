"""Open surveyed Lucerne bridge families while retaining their roof supports."""
from collections import defaultdict
from dataclasses import dataclass

import numpy as np

from forms import Mesh, TRIANGLES, UP

A = 'SM_DO_LucerneBridge01_MiddlePiece_A'
B = 'SM_DO_LucerneBridge01_MiddlePiece_B'
BOUNDS = {A: [-8., -4.38, 0., 8.7, 4.38, 19.32],
          B: [-8., -4.38, 0., 8., 4.38, 16.19]}
HALF_WIDTH = 2.69
DECK_DEPTH = .30
# Keep the edge across the first stair nosing after tile-local quantization.
LANDING_OVERLAP = .015
ROOF_THICKNESS = .15
POST_WIDTH = .30
POST_OFFSET = 2.50
EAVE = 15.0
# The A and B projections share the central ridge. Only the A variant
# changes slope, beginning 3.10 m past the placement towards the bank.
RIDGE = BOUNDS[B][5] - ROOF_THICKNESS
PORTAL = BOUNDS[A][5] - ROOF_THICKNESS
BREAK = 3.10
POSITION_TOLERANCE = .12
ROTATION_TOLERANCE = .003


@dataclass
class Axis:
    origin: np.ndarray
    direction: np.ndarray
    stations: np.ndarray
    signs: tuple
    families: tuple
    pivot: float
    anchors: tuple
    ends: tuple
    floor: tuple
    grounded: tuple
    names: tuple

    def __post_init__(self):
        self.origin = np.asarray(self.origin, dtype=float)
        self.direction = np.asarray(self.direction, dtype=float)
        self.direction /= np.linalg.norm(self.direction)
        self.stations = np.asarray(self.stations, dtype=float)
        self.side = np.array([-self.direction[1], self.direction[0]])
        self.edges = np.r_[self.ends[0], (self.stations[:-1]+self.stations[1:])/2,
                           self.ends[1]]

    def height(self, station):
        x0, x1 = self.ends
        y0, y1 = self.floor
        return y0 + (station-x0)*(y1-y0)/(x1-x0)


# Station positions and family splits are measured from the raw instance placements.
AXES = {
    'south': Axis((5788.56, 7013.11), (.9219, .3874),
                  (0., 15.9608, 31.9662, 47.9425, 63.9125, 79.9087),
                  (-1, 1, 1, 1, 1, 1), ({0}, {1, 2, 3, 4, 5}), 29.8,
                  ((-12., 42.23), (96., 39.80)), (-8.7, 87.82),
                  (41.663, 41.59), (True, False), (A, B, B, B, B, A)),
    'north': Axis((5801.37, 6968.61), (.9921, .1258),
                  (0., 15.9968, 31.9613, 47.9407, 63.9363, 79.9008),
                  (-1, -1, 1, -1, -1, 1), ({0, 1}, {2}, {3, 4}, {5}), 29.03,
                  ((-12., 41.65), (92., 41.42)), (-8.7, 88.6008),
                  (41.033, 41.053), (True, True), (A, B, B, B, B, A)),
    'west': Axis((5646.79, 6811.35), (.9585, -.2852),
                 (0., 15.9995, 31.9713, 47.968),
                 (-1, -1, 1, 1), ({0, 1}, {2, 3}), 26.1,
                 ((-16., 37.33), (64., 36.40)), (-7.93, 55.96),
                 (37.89, 37.89), (False, False), (A, B, B, A)),
    'short': Axis((5880.08, 6666.94), (.9035, -.4286), (0., 15.906),
                  (1, 1), ({0, 1},), 31., ((-12., 42.7), (28., 42.7)),
                  (-8., 23.906), (42.392, 42.54), (True, True), (B, B)),
}


def _position(part, axis):
    try:
        t = np.asarray(part['transform'], dtype=float)
        if t.shape != (6,) or not np.isfinite(t).all():
            return None
        delta = t[4:] - axis.origin
        station, side = delta @ axis.direction, delta @ axis.side
        index = int(np.argmin(np.abs(axis.stations-station)))
        sign = axis.signs[index]
        name = axis.names[index]
        rotation = np.r_[sign*axis.direction, sign*axis.side]
        if (part['name'] != name or abs(side) > POSITION_TOLERANCE
                or abs(station-axis.stations[index]) > POSITION_TOLERANCE
                or not np.allclose(t[:4], rotation, atol=ROTATION_TOLERANCE, rtol=0)):
            return None
        return index
    except (KeyError, TypeError, ValueError):
        return None


def _family(parts):
    for axis in AXES.values():
        indices = [_position(part, axis) for part in parts]
        if (None not in indices and len(set(indices)) == len(indices)
                and set(indices) in axis.families):
            return axis, indices
    return None


def matches(slug, parts):
    return bool(slug == 'vikendi' and parts and _family(parts))


def _entrance(mesh, axis, hinge, *, edge):
    # Split the two skins along the same valley, from the common ridge
    # to the outer eave. Opposite diagonals would intersect on a bent panel.
    triangles = TRIANGLES.copy()
    triangles[2:4] = [[4, 6, 5], [4, 7, 6]]
    for side in (-HALF_WIDTH, HALF_WIDTH):
        lower = np.array([(hinge, RIDGE, 0.), (edge, PORTAL, 0.),
                          (edge, EAVE, side), (hinge, EAVE, side)]) + axis.pivot*UP
        if (edge-hinge)*side < 0:
            lower = lower[[0, 3, 2, 1]]
        panel = np.vstack((lower, lower + ROOF_THICKNESS * UP))
        for face in panel[triangles]:
            mesh.triangle(face, role='roof')


def _roof(mesh, axis, index):
    width = HALF_WIDTH
    start, end = axis.edges[index:index+2]
    if axis.names[index] == A:
        sign = axis.signs[index]
        hinge = axis.stations[index] + sign * BREAK
        _entrance(mesh, axis, hinge, edge=end if sign > 0 else start)
        start, end = (start, hinge) if sign > 0 else (hinge, end)
    eave, ridge = axis.pivot+EAVE, axis.pivot+RIDGE
    for left, right, low, high in ((-width, 0., eave, ridge),
                                   (0., width, ridge, eave)):
        mesh.panel([(start, low, left), (end, low, left),
                    (end, high, right), (start, high, right)],
                   ROOF_THICKNESS, role='roof')


def _slab(mesh, stations, sides, *, heights):
    a, b = stations
    left, right = sides
    h = np.asarray(heights) - DECK_DEPTH
    mesh.panel([(a, h[0, 0], left), (b, h[1, 0], left),
                (b, h[1, 1], right), (a, h[0, 1], right)], DECK_DEPTH, role='deck')


def _ground(axis, stations, field):
    side = np.array([-HALF_WIDTH, 0., HALF_WIDTH])
    xy = (axis.origin + stations[:, None, None]*axis.direction
          + side[None, :, None]*axis.side).reshape(-1, 2)
    corner = np.floor((xy-np.asarray(field.origin))/field.step)*field.step + field.origin
    uv = (xy-corner)/field.step
    offsets = field.step*np.array([[0, 0], [1, 0], [0, 1], [1, 1]])
    nodes = (corner[:, None, :] + offsets).reshape(-1, 2)
    h = np.asarray(field.sample(nodes[:, 0], nodes[:, 1], raw=False)).reshape(-1, 4)
    u, v = uv.T
    lower = h[:, 0] + u*(h[:, 1]-h[:, 0]) + v*(h[:, 2]-h[:, 0])
    upper = h[:, 3] + (1-u)*(h[:, 2]-h[:, 3]) + (1-v)*(h[:, 1]-h[:, 3])
    return np.where(u+v <= 1, lower, upper).reshape(-1, 3)


def _landing(mesh, axis, stations, *, field):
    ground = _ground(axis, stations, field)
    if not np.isfinite(ground).all():
        raise ValueError('invalid bridge landing terrain')
    is_first = stations[0] < 0
    edge = 0 if is_first else -1
    distance = np.abs(stations-stations[edge]) / (stations[-1]-stations[0])
    base = axis.height(stations)[:, None]
    heights = np.maximum(base+(ground[edge]-base[edge]+.03)*(1-distance[:, None]), ground+.03)
    for i in range(len(stations)-1):
        for j, sides in enumerate(((-HALF_WIDTH, 0.), (0., HALF_WIDTH))):
            _slab(mesh, stations[i:i+2], sides, heights=heights[i:i+2, j:j+2])


def _deck(mesh, axis, index, *, field):
    start, end = axis.edges[index:index+2]
    lo = index == 0 and axis.grounded[0]
    hi = index == len(axis.stations)-1 and axis.grounded[1]
    if lo:
        _landing(mesh, axis, np.linspace(start-LANDING_OVERLAP, start+4, 9), field=field)
        start += 4
    elif index == 0:
        start -= LANDING_OVERLAP
    if hi:
        _landing(mesh, axis, np.linspace(end-4, end+LANDING_OVERLAP, 9), field=field)
        end -= 4
    elif index == len(axis.stations)-1:
        end += LANDING_OVERLAP
    h = np.array([axis.height(start), axis.height(end)])
    _slab(mesh, (start, end), (-HALF_WIDTH, HALF_WIDTH), heights=np.repeat(h[:, None], 2, axis=1))


def _samples(axis, stations, field):
    xy = np.array([axis.origin + station*axis.direction + s*POST_OFFSET*axis.side
                   for station in stations for s in (-1, 1)])
    values = np.asarray(field.sample(xy[:, 0], xy[:, 1], raw=False), dtype=float)
    if values.shape != (len(xy),) or not np.isfinite(values).all():
        return None
    return values.reshape(-1, 2)


def _supports(mesh, axis, station, *, ground):
    deck = axis.height(station)
    half = POST_WIDTH/2
    for side, level in zip((-POST_OFFSET, POST_OFFSET), ground):
        # A pier is confined to the source footprint and never crosses the channel.
        bottom = max(axis.pivot, float(level))
        top = deck-DECK_DEPTH+.05
        if bottom < top:
            mesh.box((station-half, bottom, side-half), (station+half, top, side+half))
        mesh.box((station-half, deck-.15, side-half),
                 (station+half, axis.pivot+EAVE+.02, side+half))


def _post_stations(axis, index):
    stations = [axis.stations[index]]
    if index == 0 and not axis.grounded[0]:
        stations.append(axis.ends[0]+.16)
    if index == len(axis.stations)-1 and not axis.grounded[1]:
        stations.append(axis.ends[1]-.16)
    return stations


def _valid_part(part, axis):
    return (np.allclose(part['local_bounds_m'], BOUNDS[part['name']], atol=.03, rtol=0)
            and abs(part['origin_height_m'] - axis.pivot) <= .03)


def build(parts, old, field):
    match = _family(parts)
    if not old or match is None or field is None:
        return None
    axis, indices = match
    if not all(_valid_part(part, axis) for part in parts):
        return None
    stations = [_post_stations(axis, index) for index in indices]
    ground = _samples(axis, [point for group in stations for point in group], field)
    if ground is None:
        return None
    template = {'transform': [*axis.direction, *axis.side, *axis.origin], 'origin_height_m': 0.}
    layers = defaultdict(list)
    levels = iter(ground)
    for index, points in zip(indices, stations):
        mesh = Mesh(template)
        _deck(mesh, axis, index, field=field)
        _roof(mesh, axis, index)
        for point in points:
            _supports(mesh, axis, point, ground=next(levels))
        for layer in mesh.layers:
            layers[layer].append(mesh.faces(layer))
    return {name: np.concatenate(faces) for name, faces in layers.items()}

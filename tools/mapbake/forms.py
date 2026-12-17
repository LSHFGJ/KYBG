"""Small solid primitives in the placement's local east, up, south frame."""
from collections import defaultdict

import numpy as np
from engine.meshkit import extrude
from engine.solids import Mesh as Solid
from shapely.geometry import Polygon

# Four perimeter corners of each of the two opposite faces.
FACES = np.array([(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1),
                  (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)])
TRIANGLES = FACES[:, (0, 1, 2, 0, 2, 3)].reshape(-1, 3)
UP = np.array([0., 1., 0.])
EAST = np.array([1., 0., 0.])


def clip_polygon(poly, distances):
    """Keep the nonpositive side of a plane, including any boundary segment."""
    result = []
    for i, current in enumerate(poly):
        previous = poly[i - 1]
        a, b = distances[i - 1], distances[i]
        if (a < 0 < b) or (b < 0 < a):
            result.append(previous + (current - previous) * (a / (a - b)))
        if b <= 0:
            result.append(current)
    return np.asarray(result).reshape(-1, 3)


def prism(plan, *, bottom, top):
    """Extrude a cut footprint, preserving disconnected regions and holes."""
    solid = Solid()
    extrude(solid, plan, bottom=bottom, top=top)
    if not solid.indices:
        return np.empty((0, 3, 3), dtype="<f4")
    faces = np.asarray(solid.positions, dtype="<f4")[solid.indices].reshape(-1, 3, 3)
    a, b, c = faces.transpose(1, 0, 2)
    return faces[np.any(np.cross(b-a, c-a) != 0, axis=1)]


class Mesh:
    def __init__(self, part):
        a, b, c, d, east, south = part["transform"]
        self.origin = np.array([east, part["origin_height_m"], south])
        self.basis = np.array([(a, 0, b), (0, 1, 0), (c, 0, d)])
        self.layers = defaultdict(list)

    def faces(self, layer):
        values = self.layers.get(layer)
        if not values:
            return np.empty((0, 3, 3), dtype="<f4")
        return np.concatenate(values).astype("<f4")

    def world(self, points):
        return np.asarray(points) @ self.basis + self.origin

    def _solid(self, corners, role):
        self.layers[role + "_0"].append(corners[TRIANGLES])

    def box(self, low, high, *, role="wall"):
        x, y, z = low
        X, Y, Z = high
        if min(X-x, Y-y, Z-z) <= 0:
            raise ValueError("empty box")
        bottom = [(x, y, z), (X, y, z), (X, y, Z), (x, y, Z)]
        self.panel(bottom, Y-y, role=role)

    def panel(self, bottom, thickness, *, role="roof"):
        points = self.world(bottom)
        self._solid(np.vstack((points, points + UP * thickness)), role)

    def deck_strip(self, rows, *, width, depth):
        """Join left, centre and right heights without walls at the internal seams."""
        offsets = (-width, 0., width)
        for j, ((a, near), (b, far)) in enumerate(zip(rows, rows[1:])):
            for i, (x, y) in enumerate(zip(offsets, offsets[1:])):
                top = self.world([(x, near[i], a), (y, near[i+1], a),
                                  (y, far[i+1], b), (x, far[i], b)])
                vertices = np.vstack((top-UP*depth, top))
                # Preserve the triangulation of the former panels on graded roads.
                outside = [True, True, j == 0, i == 1, j == len(rows)-2, i == 0]
                indices = TRIANGLES[np.repeat(outside, 2)]
                self.layers["deck_0"].append(vertices[indices])

    def triangle(self, points, *, role="wall"):
        self.layers[role + "_0"].append(self.world(points)[None, :, :])

    def footprint(self, part, thickness, *, top, role):
        """Extrude the main world-space outline, including any edge recesses."""
        polygon = max((Polygon(r) for r in part["outlines"]), key=lambda p: p.area)
        body = Solid()
        y = self.origin[1] + top
        extrude(body, polygon.buffer(0).simplify(.08), bottom=y-thickness, top=y)
        if not body.indices:
            raise ValueError(f"empty outline for {part['name']}")
        triangles = np.asarray(body.positions)[body.indices].reshape(-1, 3, 3)
        self.layers[role + "_0"].append(triangles)

    def beam(self, start, end, width, *, role="wall"):
        """A square section with width in world metres, including scaled cranes."""
        a, b = self.world([start, end])
        axis = b - a
        length = np.linalg.norm(axis)
        if length == 0 or width <= 0:
            raise ValueError("empty beam")
        axis /= length
        ref = UP if abs(axis[1]) < .99 else EAST
        u = np.cross(ref, axis)
        u *= (width / 2) / np.linalg.norm(u)
        v = np.cross(u, axis)
        corners = np.array([-u-v, u-v, u+v, v-u])
        self._solid(np.vstack((a + corners, b + corners)), role)

import unittest

import numpy as np

import city_spans as bridge
import north_spans as north
from survey import heights


class Banks:
    def sample(self, east, south, *, raw=False):
        if raw:
            return 16.5
        if east < 5360:
            return 16.2
        if east > 5760:
            return 15.
        return -3.


def family(west):
    anchor = np.array([5373.06, 2333.84]) if west else np.array([5747.19, 2267.88])
    axes = np.array([[.985, -.174], [.174, .985]]) * (1 if west else -1)
    parts = []

    def place(name, coordinate, *, basis=axes, y=16.4, bounds=None):
        x, z = anchor + coordinate @ axes
        size = bounds if bounds else bridge.BOUNDS[name]
        a, b, low, c, d, high = size
        outline = np.array([[a,b], [c,b], [c,d], [a,d], [a,b]]) @ basis + [x,z]
        parts.append(dict(name=name, transform=[*basis.ravel(), x, z], origin_height_m=y,
                          local_bounds_m=size, vertical_bounds_m=[low+y, high+y], outlines=[outline]))

    place(bridge.EDGE, [0, 0])
    place(bridge.END, [0, 0], basis=-axes)
    for i in range(5 if west else 4):
        place(bridge.SPAN, [10+i*40, 0])
    for station, sign in [(6, 1), (134, -1), (141.5, 1)]:
        for side in [-6.2, 6.2]:
            basis = np.array([1.61*axes[1], -axes[0]]) * sign
            place(north.WALL, [station, side], basis=basis, y=1.10, bounds=north.BOUNDS[north.WALL])
    if west:
        place(bridge.FLOOR, [190, .15], basis=np.array([-.807*axes[1], .543*axes[0]]), y=-2.15)
        place(bridge.PIER, [190, .15], y=16.38)
    else:
        place(north.WOOD, [107.2, 5.9], basis=np.array([[.337, .942], [-.942, .337]]),
              y=16.16, bounds=north.BOUNDS[north.WOOD])
    return parts


class NorthernSpansTest(unittest.TestCase):
    def build(self, west):
        group = family(west)
        self.assertTrue(north.matches("rondo", group))
        layers = north.build(group, {"roof_0": np.ones((1, 3, 3))}, Banks())
        self.assertEqual(set(layers), {"wall_0", "deck_0"})
        for tri in layers.values():
            a, b, c = tri.transpose(1, 0, 2)
            self.assertTrue(np.isfinite(tri).all())
            self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0))
        return layers

    def test_both_tiles_join_on_three_lines_and_leave_the_river_open(self):
        both = [self.build(True), self.build(False)]
        road = np.concatenate([p["deck_0"] for p in both])
        wall = np.concatenate([p["wall_0"] for p in both])
        left = np.array([5373.06, 2333.84])
        right = np.array([5747.19, 2267.88])
        axis = (right-left)/np.linalg.norm(right-left)
        across = [-axis[1], axis[0]]
        for z in (0, -8, 8):
            points = np.linspace(left, right, 1523) + np.multiply(z, across)
            np.testing.assert_allclose(heights(road, points), 16.52, atol=.005)
            self.assertLessEqual(heights(wall, points).max(), 16.52)
        self.assertFalse(np.isfinite(heights(wall, np.array([left + 65*axis, right - 65*axis]))).any())
        feet = [left - axis*36.14, right + axis*36.14]
        np.testing.assert_allclose(heights(road, np.array(feet)), [16.2, 15], atol=.03)
        self.assertAlmostEqual(18.24, float(wall[:, :, 1].max()), delta=.001)

    def test_reject_wrong_owner_missing_end_and_moved_span(self):
        bad = family(False)
        self.assertFalse(north.matches("taego", bad))
        self.assertFalse(north.matches("rondo", bad[1:]))
        bad[3]["transform"][4] += 3
        self.assertFalse(north.matches("rondo", bad))
        bad = family(True)
        bad[3]["origin_height_m"] += 2
        self.assertIsNone(north.build(bad, {"wall_0": []}, Banks()))

    def test_reject_unsupported_terrain(self):
        class NoBanks:
            def sample(self, *point, raw=False):
                return 16.5 if raw else -20.
        self.assertIsNone(north.build(family(True), {"wall_0": []}, NoBanks()))

import unittest

import numpy as np

import desert_spans as bridge


def part(name, transform=None, height=27.85):
    return {"name": name, "transform": transform or [-.998, .056, -.056, -.998, 1374.39, 6090.48],
            "origin_height_m": height}


class DesertSpansTest(unittest.TestCase):
    def test_ramp_meets_terrain_and_does_not_replace_a_group(self):
        p = part("Desert_Bridge_Ramp", [-.998, .056, -.056, -.998, 1363.05, 5887.98])
        p["local_bounds_m"] = [-.15, 0, -4.5, 26.37, 20.42, 2.1]
        self.assertTrue(bridge.belongs(p["name"]))
        self.assertFalse(bridge.matches("miramar", [p, part("Desert_Bridge_01")]))

        class Bank:
            def sample(self, east, south):
                return 24.

        deck = bridge.build([p], field=Bank())["deck_0"]
        self.assertAlmostEqual(29.95, float(deck[:, :, 1].max()), places=3)
        self.assertAlmostEqual(24., float(deck[deck[:, :, 2] < 5869, 1].max()), delta=.1)
        p["transform"][4:] = [100, 100]
        with self.assertRaises(ValueError):
            bridge.build([p], field=Bank())

    def test_real_span_dimensions_and_finite_triangles(self):
        layers = bridge.build([part("Desert_Bridge_01")])
        deck = layers["deck_0"]
        self.assertEqual(np.dtype("<f4"), deck.dtype)
        self.assertEqual((12, 3, 3), deck.shape)
        self.assertAlmostEqual(29.95, float(deck[:, :, 1].max()), places=3)
        for tris in layers.values():
            self.assertTrue(np.isfinite(tris).all())
            self.assertTrue(np.all(np.linalg.norm(np.cross(tris[:, 1] - tris[:, 0],
                                                          tris[:, 2] - tris[:, 0]), axis=1) > 1e-5))
        self.assertAlmostEqual(67.5, bridge.SPAN_LENGTH["Desert_Bridge_01"])

    def test_strict_map_family_and_transform(self):
        p = part("Desert_Bridge_01")
        self.assertTrue(bridge.matches("miramar", [p, part(bridge.SPLICE)]))
        self.assertFalse(bridge.matches("erangel", [p]))
        self.assertFalse(bridge.matches("miramar", [p, part("unknown")]))
        self.assertFalse(bridge.matches("miramar", [part("Desert_Bridge_01", [0, 0, 0, 0, 1, 2])]))
        self.assertFalse(bridge.matches("miramar", [part(bridge.SPLICE)]))

    def test_support_reaches_sampled_road_and_rejects_other_sites(self):
        self.assertTrue(bridge.belongs(bridge.SUPPORT))
        self.assertFalse(bridge.belongs("Desert_Bridge_01"))
        p = part(bridge.SUPPORT, [.999, -.054, .054, .999, 1371.04, 6078.36], -9.8)
        wall = bridge.build([p])["wall_0"]
        self.assertAlmostEqual(29.75, float(wall[:, :, 1].max()), places=3)
        class LowGround:
            def sample(self, x, z):
                return -37
        embedded = bridge.build([p], field=LowGround())["wall_0"]
        self.assertLess(embedded[:, :, 1].min(), -37)
        self.assertAlmostEqual(29.75, float(embedded[:, :, 1].max()), places=3)
        p["transform"][4:] = [0, 0]
        with self.assertRaises(ValueError):
            bridge.build([p])

    def test_rotated_adjacent_spans_meet_at_same_height(self):
        first = part("Desert_Bridge_01")
        second = part("Desert_Bridge_01", [-.998, .056, -.056, -.998, 1370.61, 6023.0])
        a, b = [bridge.build([p])["deck_0"] for p in (first, second)]
        self.assertAlmostEqual(float(a[:, :, 1].max()), float(b[:, :, 1].max()), places=5)
        a_end = np.array([1374.39, 6090.48]) + 67.5 * np.array([-.056, -.998])
        b_start = np.array(second["transform"][4:])
        self.assertLess(np.linalg.norm(a_end - b_start), .2)
        axis = np.array([-.056, -.998])
        self.assertGreater(((a[:, :, [0, 2]] - a_end) @ axis).max(), .4)
        self.assertLess(((b[:, :, [0, 2]] - b_start) @ axis).min(), -.4)


if __name__ == "__main__":
    unittest.main()

import unittest

import numpy as np
from shapely.geometry import Polygon

import bay_bridge as bridge
import bay_grade as grade
from forms import prism
from survey import heights


class Field:
    def __init__(self, ground=-4.):
        self.ground = ground

    def sample(self, east, south, *, raw=False):
        return self.ground


class GradeTests(unittest.TestCase):
    def setUp(self):
        self.ring = np.vstack((bridge.SPLINE, bridge.SPLINE[0]))
        self.original = prism(Polygon(self.ring), bottom=4.82, top=5.2)

    def test_slope_joins_west_and_preserves_bridge_clearance(self):
        result = grade.replace(self.ring, self.original, Field())
        self.assertEqual(result.dtype, np.dtype('<f4'))
        points = []
        for across in (.1, .5, .9):
            west = (1-across)*self.ring[1] + across*self.ring[2]
            east = (1-across)*self.ring[0] + across*self.ring[3]
            points.extend(west + (east-west)*t for t in np.linspace(0.001, .999, 25))
        points = np.array(points)
        profile = heights(result, points).reshape(3, 25)
        self.assertTrue(np.isfinite(profile).all())
        np.testing.assert_allclose(profile[:, 0], 2.7, atol=.02)
        self.assertLess(np.max(np.abs(np.diff(profile, axis=1))), .3)
        side = ((points-bridge.ORIGIN) @ bridge.FRAME.T)[:, 1]
        np.testing.assert_allclose(heights(result, points[side <= 14.5]), 5.2, atol=.002)
        self.assertAlmostEqual(result[:, :, 1].min(), 2.32, delta=.001)
        self.assertAlmostEqual(result[:, :, 1].max(), 5.2, delta=.001)
        inverted = result.copy()
        inverted[:, :, 1] *= -1
        np.testing.assert_allclose(heights(result, points) + heights(inverted, points),
                                   .38, atol=.002)
        self.assertFalse(np.isfinite(heights(result, np.array([[6900., 6240.]]))).any())

    def test_reject_other_ring_bad_original_and_ground_conflict(self):
        other = np.array([[7137.59, 6265.97], [7085.62, 6256.8],
                          [7081.51, 6280.1], [7133.48, 6289.27]])
        self.assertIsNone(grade.replace(other, self.original, Field()))
        self.assertIsNone(grade.replace(self.ring, self.original + [0., -2.5, 0.], Field()))
        self.assertIsNone(grade.replace(self.ring, self.original, Field(3.)))
        self.assertIsNone(grade.replace(self.ring, self.original, Field(float('nan'))))


if __name__ == '__main__':
    unittest.main()

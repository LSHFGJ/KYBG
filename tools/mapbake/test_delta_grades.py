import unittest

import numpy as np
from shapely.geometry import Polygon

import delta_grades as grades
from survey import heights


SLIP = [(6455.71, 4370.83), (6463.6, 4370.84), (6463.6, 4370.66),
        (6513.52, 4370.06), (6516.48, 4369.92), (6515.98, 4362.05),
        (6513.43, 4362.17), (6463.61, 4362.76), (6463.61, 4355.65), (6455.72, 4355.64)]
LEDGE = [(6421.83, 1860.3), (6421.84, 1956.71), (6422.31, 1957.29),
         (6421.84, 1957.29), (6421.85, 2035.23), (6421.71, 2035.38),
         (6421.85, 2035.52), (6421.85, 2036.26), (6424.01, 2038.83),
         (6424.01, 2040.87), (6425.82, 2040.87), (6427.64, 2043.43),
         (6429.74, 2043.41), (6437.21, 2050.88), (6438.74, 2049.34),
         (6439.06, 2049.66), (6443.12, 2045.61), (6437.89, 2040.38),
         (6432.66, 2035.15), (6429.74, 2032.24), (6429.73, 1860.3)]


class Survey:
    def sample(self, x, z, *, raw=False):
        if not raw:
            return -2.
        if z < 2200:
            return 15.4 if z < 1956 else 21.
        return np.interp(x, [6464, 6476, 6488, 6500, 6512, 6516], [4.9, 4.1, 2.5, .9, -.2, -.8])


class Constant:
    def sample(self, x, z, *, raw=False):
        return 3.3


class DeltaGradeTests(unittest.TestCase):
    def check_plan(self, ring, faces):
        self.assertTrue(np.isfinite(faces).all())
        a, b, c = faces.astype(float).transpose(1, 0, 2)
        normals = np.cross(b-a, c-a)
        self.assertTrue((np.linalg.norm(normals, axis=1) > 0).all())
        self.assertAlmostEqual(np.maximum(normals[:, 1], 0.).sum()/2, Polygon(ring).area, delta=.1)

    def test_access_ramp_runs_down_to_the_water(self):
        faces = grades.slipway(SLIP, None, Survey())
        self.check_plan(SLIP, faces)
        x = np.linspace(6458., 6515.8, 257)
        for z in [4363.5, 4366., 4369.]:
            h = heights(faces, np.stack([x, np.full_like(x, z)], axis=1))
            self.assertAlmostEqual(h[0], 5., places=3)
            self.assertAlmostEqual(h[-1], -.8, delta=.12)
            self.assertLessEqual(np.max(abs(np.diff(h))), .03)
            self.assertAlmostEqual(h[26], 5., delta=.06)
        self.assertIsNone(grades.slipway(SLIP, None, Constant()))

    def test_fence_bases_follow_two_discrete_levels_in_the_wind_farm(self):
        faces = grades.terraces(LEDGE, None, Survey())
        self.check_plan(LEDGE, faces)
        probes = np.array([[6426., z] for z in (1860.6, 1900., 1954., 1958., 2030.)])
        np.testing.assert_allclose(heights(faces, probes), [15.4, 15.4, 15.4, 21., 21.], atol=.01)
        self.assertIsNone(grades.terraces(LEDGE, None, Constant()))

    def test_reject_an_altered_site(self):
        for method, ring in [(grades.slipway, SLIP), (grades.terraces, LEDGE)]:
            self.assertIsNone(method(np.asarray(ring)+[2., 0.], None, Survey()))
            self.assertIsNone(method(ring[:3], None, Survey()))

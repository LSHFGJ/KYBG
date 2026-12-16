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
    def test_road_ends_before_destroyed_wall_and_meets_the_west_bank(self):
        ring = [(6824.44, 4301.39), (6817.26, 4303.27), (6810.1, 4305.3), (6802.97, 4307.5),
                (6795.88, 4309.89), (6798.51, 4317.34), (6805.39, 4315.02), (6812.33, 4312.87),
                (6819.33, 4310.89), (6826.38, 4309.04), (6833.47, 4307.29), (6840.6, 4305.62),
                (6862.14, 4300.73), (6860.36, 4293.04), (6838.83, 4297.93), (6831.64, 4299.62)]

        class Wall:
            def sample(self, x, z, *, raw=False):
                if raw:
                    return 5. if x < 6861. else 21.2
                return 4.13 if z < 4312. else 4.61

        faces = grades.wall_approach(ring, None, Wall())
        self.check_plan(ring, faces)
        samples = np.array([[6797.3, 4313.6], [6805., 4311.], [6840., 4302.], [6859., 4297.]])
        np.testing.assert_allclose(heights(faces, samples), [4.45, 5., 5., 5.], atol=.05)
        self.assertFalse(np.isfinite(heights(faces, np.array([[6868., 4295.]]))[0]))
        self.assertIsNone(grades.wall_approach(ring, None, Constant()))
        self.assertIsNone(grades.wall_approach(ring, faces, Wall()))

    def test_roof_at_tunnel_does_not_lift_the_last_section_of_road(self):
        ring = [(5596.61, 3375.89), (5589.2, 3378.59), (5590.85, 3383.13),
                (5593.74, 3384.89), (5599.18, 3382.91)]

        class Entrance:
            def sample(self, x, z, *, raw=False):
                return (17.5 if z < 3379. else 24.4) if raw else 13.

        fresh = grades.tunnel(ring, None, Entrance())
        self.check_plan(ring, fresh)
        self.assertAlmostEqual(float(fresh[:, :, 1].max()), 17.5, places=3)
        self.assertIsNone(grades.tunnel(ring, None, Constant()))

    def test_station_approach_meets_the_ground_below_the_stop(self):
        ring = [(6190.71, 4403.56), (6190.74, 4409.91), (6198.64, 4409.87), (6198.6, 4403.51)]

        class Stop:
            def sample(self, x, z, *, raw=False):
                return (24.3 if z < 4406 else 5.1) if raw else 4.8

        faces = grades.station(ring, None, Stop())
        self.check_plan(ring, faces)
        self.assertLess(float(faces[:, :, 1].min()), 4.8)
        self.assertAlmostEqual(float(faces[:, :, 1].max()), 5.1, places=3)
        self.assertIsNone(grades.station(ring, None, Constant()))

    def test_coastal_surface_break_stays_at_the_measured_ledge(self):
        ring = [(3068.17, 3858.), (3068.87, 3866.67), (3148.89, 3849.06),
                (3151.13, 3848.18), (3165.45, 3842.64), (3162.48, 3835.33),
                (3148.43, 3840.77)]

        class Coast:
            def sample(self, x, z, *, raw=False):
                return (32.1 if x < 3149 else 24.3) if raw else 20.

        faces = grades.coast(ring, None, Coast())
        self.check_plan(ring, faces)
        pts = np.array([[3107., 3857.], [3146., 3846.], [3152., 3844.], [3163., 3839.]])
        np.testing.assert_allclose(heights(faces, pts), [32.1, 32.1, 24.35, 24.35], atol=.01)
        self.assertIsNone(grades.coast(ring, None, Constant()))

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

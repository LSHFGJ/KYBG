import unittest

import numpy as np

import mid_spans


def parts():
    rows = [
        (mid_spans.END, 6088.73, 3300.42, False),
        (mid_spans.END, 6199.96, 3264.13, True),
        *[(mid_spans.SPAN, x, z, False) for x, z in (
            (6088.73, 3300.42), (6107.26, 3294.37), (6125.81, 3288.32),
            (6144.34, 3282.27), (6162.88, 3276.23), (6181.42, 3270.18))],
        *[(mid_spans.SIDE, x, z, False) for x, z in (
            (6091.31, 3308.4), (6086.1, 3292.43), (6109.85, 3302.35),
            (6104.64, 3286.38), (6128.4, 3296.31), (6123.18, 3280.34),
            (6141.72, 3274.29), (6146.93, 3290.26), (6165.47, 3284.21),
            (6160.26, 3268.24), (6184., 3278.16), (6178.79, 3262.19))],
    ]
    result = []
    for name, x, z, reverse in rows:
        sign = -1 if reverse else 1
        result.append(dict(name=name, transform=[sign*.9507, sign*-.3102,
                           sign*.3102, sign*.9507, x, z],
                           origin_height_m=5.74 if name == mid_spans.SIDE else 5.37,
                           local_bounds_m=mid_spans.BOUNDS[name]))
    return result


class Field:
    def sample(self, east, south, raw=False):
        t = (east-6088.73)*.9507 - (south-3300.42)*.3102
        if raw:
            if t < -19:
                return 5.26
            if t > 136:
                return 5.5
            return 5.7 if 5 < t < 112 else 6.8
        return 5.26 if t < -19 else 5.5 if t > 136 else 0.


def hits(triangles, east, south):
    result = []
    for triangle in triangles:
        p = triangle[:, (0, 2)].astype(float)
        matrix = np.stack((p[1]-p[0], p[2]-p[0]), axis=1)
        if abs(np.linalg.det(matrix)) < 1e-7:
            continue
        u, v = np.linalg.solve(matrix, [east-p[0, 0], south-p[0, 1]])
        if u >= -1e-5 and v >= -1e-5 and u+v <= 1.00001:
            result.append(triangle[0, 1] + u*(triangle[1, 1]-triangle[0, 1])
                          + v*(triangle[2, 1]-triangle[0, 1]))
    return result


class MidSpanTests(unittest.TestCase):
    def test_group_and_exceptions(self):
        p = parts()
        self.assertTrue(mid_spans.matches('taego', p))
        self.assertFalse(mid_spans.matches('rondo', p))
        self.assertFalse(mid_spans.matches('taego', p[:-1]))
        p[-1]['transform'][4] += 1
        self.assertFalse(mid_spans.matches('taego', p))
        p = parts()
        p[-1]['name'] = 'SM_Tiger_Bridge_Small_02'
        self.assertFalse(mid_spans.matches('taego', p))

    def test_open_bridge_and_banks(self):
        old = {'wall_0': np.zeros((1, 3, 3), dtype='<f4')}
        layers = mid_spans.build(parts(), old, Field())
        self.assertIsNotNone(layers)
        deck = layers['deck_0']
        self.assertTrue(np.isfinite(deck).all())
        self.assertEqual(np.dtype('<f4'), deck.dtype)
        self.assertGreater(np.max(deck[:, :, 1]), 5.7)
        self.assertLess(np.min(deck[:, :, 1]), 5.26)
        for station in (10., 30., 50., 70., 90., 110.):
            east = 6088.73 + .9507*station
            south = 3300.42 - .3102*station
            self.assertTrue(any(abs(y-5.74) < .01 for y in hits(deck, east, south)))
            self.assertEqual([], hits(layers['wall_0'], east, south))
        for triangles in layers.values():
            cross = np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0])
            self.assertTrue(np.all(np.linalg.norm(cross, axis=1) > 1e-5))

    def test_reject_unexpected_geometry_and_field(self):
        p = parts()
        p[0]['origin_height_m'] += 1
        self.assertIsNone(mid_spans.build(p, {'wall_0': np.zeros((1, 3, 3))}, Field()))
        self.assertIsNone(mid_spans.build(parts(), {}, Field()))
        self.assertIsNone(mid_spans.build(parts(), {'wall_0': np.zeros((1, 3, 3))}, None))
        class BadField(Field):
            def sample(self, east, south, raw=False):
                return 10.
        self.assertIsNone(mid_spans.build(parts(), {'wall_0': np.zeros((1, 3, 3))}, BadField()))

    def test_piers_overlap_the_edge_beam(self):
        layers = mid_spans.build(parts(), {'wall_0': np.zeros((1, 3, 3))}, Field())
        walls = layers['wall_0']
        for station in (72.503, 100.998):
            for offset in (-8.2, 8.2):
                x = 6088.73 + .9507*station + .3102*offset
                z = 3300.42 - .3102*station + .9507*offset
                self.assertTrue(any(y <= 3.34 for y in hits(walls, x, z)))

    def test_sides_overlap_the_continuous_edge_beam(self):
        group = parts()
        layers = mid_spans.build(group, {'wall_0': np.zeros((1, 3, 3))}, Field())
        walls = layers['wall_0']
        for part in group:
            if part['name'] != mid_spans.SIDE:
                continue
            a, b, c, d, x, z = part['transform']
            outward = .22 if (x-6088.73)*.3102 + (z-3300.42)*.9507 > 0 else -.22
            y_values = hits(walls, x + a*9.5 + c*outward, z + b*9.5 + d*outward)
            self.assertTrue(any(5.76 < y < 5.80 for y in y_values))
        for station in (0., 19.5, 39., 58.5, 78., 97.5, 117.):
            for offset in (-8.62, 8.62):
                x = 6088.73 + .9507*station + .3102*offset
                z = 3300.42 - .3102*station + .9507*offset
                self.assertTrue(any(5.76 < y < 5.80 for y in hits(walls, x, z)))


if __name__ == '__main__':
    unittest.main()

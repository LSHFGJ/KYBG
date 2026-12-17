import unittest

import numpy as np
from shapely.geometry import Point, Polygon

import city_spans as city
from forms import Mesh


class Field:
    def sample(self, east, south, *, raw=False):
        axis = np.array([.862, -.506])
        x = (np.array([east, south]) - city.TARGET) @ axis / (axis @ axis)
        if not raw:
            return 2.6 if x < -240 else (2.9 if x > 80 else -13.)
        return 5.6 if -285 <= x <= 126 else (2.6 if x < 0 else 2.9)


def parts():
    sites = {
        city.SPAN: [(-200, -1), (-160, -1), (-160, 1), (-120, 1),
                    (-80, 1), (-40, 1), (0, 1), (40, 1)],
        city.END: [(-250, -1), (90, 1)], city.EDGE: [(-250, 1), (90, -1)],
        city.FLOOR: [(x, 1) for x in (-200, -140, -100, -60, -20, 40, 80)],
        city.PIER: [(x, 1 if x < 0 else -1) for x in (-200, -140, -100, -60, -20, 40, 80)],
    }
    result = []
    for name, stations in sites.items():
        for x, direction in stations:
            east, south = 7374.36 + .862*x, 6212.14 - .506*x
            basis = [direction * v for v in (.862, -.506, .506, .862)]
            bounds = city.BOUNDS[name]
            height = -13.05 if name == city.FLOOR else 5.48 if name == city.PIER else 5.5
            part = {'name': name, 'transform': basis + [east, south],
                    'origin_height_m': height, 'local_bounds_m': bounds[:]}
            mesh = Mesh(part)
            lo, near, _, hi, far, _ = bounds
            ring = mesh.world([(lo, 0, near), (hi, 0, near), (hi, 0, far), (lo, 0, far)])
            part['outlines'] = [ring[:, (0, 2)].tolist()]
            result.append(part)
    return result


def heights(faces, point):
    x, z = point
    values = []
    for face in faces:
        poly = Polygon(face[:, (0, 2)])
        if poly.area > 1e-5 and poly.buffer(.002).covers(Point(x, z)):
            matrix = np.column_stack((face[:, 0], face[:, 2], np.ones(3)))
            values.append(float(np.linalg.solve(matrix, face[:, 1]) @ [x, z, 1]))
    return values


class CitySpansTest(unittest.TestCase):
    def test_full_carriageway_edges_and_openings(self):
        group = parts()
        old = {'wall_0': np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], dtype='<f4')}
        self.assertTrue(city.matches('rondo', group))
        result = city.build(group, old, Field())
        self.assertIsNotNone(result)
        target = next(p for p in group if p['name'] == city.SPAN and
                      np.linalg.norm(np.array(p['transform'][4:6]) - city.TARGET) < .01)
        mesh = Mesh(target)
        for x in (-240, -180, -100, -10, 20, 60, 80):
            for z in (-12, 0, 12):
                east, _, south = mesh.world([(x, 0, z)])[0]
                road = heights(result['deck_0'], (east, south))
                self.assertTrue(road, (x, z))
                self.assertAlmostEqual(Field().sample(east, south, raw=True), max(road), delta=.15)
    def test_opening_side_beams_and_piers(self):
        group = parts()
        result = city.build(group, {'wall_0': np.ones((1, 3, 3))}, Field())
        target = next(p for p in group if p['name'] == city.SPAN and
                      np.linalg.norm(np.array(p['transform'][4:6]) - city.TARGET) < .01)
        mesh = Mesh(target)
        east, _, south = mesh.world([(-100, 0, 0)])[0]
        under = heights(result['wall_0'], (east, south))
        self.assertFalse(any(-10 < h < 4 for h in under))
        for z in (-13.4, 13.4):
            east, _, south = mesh.world([(-100, 0, z)])[0]
            beam = heights(result['wall_0'], (east, south))
            self.assertTrue(any(abs(y - 2.49) < .02 for y in beam))
            self.assertTrue(any(abs(y - 5.62) < .02 for y in beam))
        for arr in result.values():
            self.assertEqual('<f4', arr.dtype.str)
            cross = np.cross(arr[:, 1] - arr[:, 0], arr[:, 2] - arr[:, 0])
            self.assertTrue(np.all(np.linalg.norm(cross, axis=1) > 1e-5))
        self.assertGreaterEqual(len(result['wall_0']), 7 * 12)
        for pier in (p for p in group if p['name'] == city.PIER):
            top_and_base = heights(result['wall_0'], pier['transform'][4:])
            self.assertTrue(any(abs(y - 4.92) < .01 for y in top_and_base))
            self.assertTrue(any(abs(y + 12.84) < .01 for y in top_and_base))

    def test_banks_join_ground_at_gentle_grade_and_narrow_ends(self):
        group = parts()
        result = city.build(group, {'wall_0': np.ones((1, 3, 3))}, Field())
        mesh = Mesh(next(p for p in group if p['name'] == city.SPAN and
                         np.linalg.norm(np.array(p['transform'][4:6]) - city.TARGET) < .01))
        for start, end in ((-286.15, -250), (90, 126.15)):
            for z in (-12, 0, 12):
                points = mesh.world([(x, 0, z) for x in np.linspace(start, end, 9)])
                levels = [max(heights(result['deck_0'], (e, n))) for e, _, n in points]
                self.assertLess(max(abs(np.diff(levels))) / ((end-start)/8), .1)
                ground_end = 0 if start < 0 else -1
                e, _, n = points[ground_end]
                self.assertAlmostEqual(Field().sample(e, n), levels[ground_end], delta=.03)
            outer = start if start < 0 else end
            e, _, n = mesh.world([(outer, 0, 13.2)])[0]
            self.assertFalse(heights(result['deck_0'], (e, n)))

    def test_rejects_changed_or_mixed_family_and_bad_surface(self):
        group = parts()
        self.assertFalse(city.matches('taego', group))
        group[1]['transform'][4] += 5
        self.assertFalse(city.matches('rondo', group))
        group = parts()
        group[1]['transform'][2] += .2
        self.assertFalse(city.matches('rondo', group))
        group = parts()
        group[1]['origin_height_m'] += 1
        self.assertIsNone(city.build(group, {'wall_0': np.ones((1, 3, 3))}, Field()))
        group = parts()
        group[-1]['name'] = 'unrelated'
        self.assertFalse(city.matches('rondo', group))
        group = parts()
        group[-1]['local_bounds_m'][3] += 1
        self.assertIsNone(city.build(group, {'wall_0': np.ones((1, 3, 3))}, Field()))
        class WrongField:
            def sample(self, *args, **kwargs):
                return 0
        self.assertIsNone(city.build(parts(), {'wall_0': np.ones((1, 3, 3))}, WrongField()))


if __name__ == '__main__':
    unittest.main()

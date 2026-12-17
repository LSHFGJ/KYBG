import unittest

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

import frost_halls


OUTLINE = [(-17.14, -9.6), (-17.14, -5.4), (-23.91, -5.4),
           (-23.91, 2), (-17.14, 2), (-17.14, 8.4), (-5.01, 8.4),
           (-5.01, 15.8), (-.11, 15.8), (-.11, 8.4), (17.3, 8.4),
           (17.3, 2), (23.91, 2), (23.91, -5.4), (17.3, -5.4),
           (17.3, -9.62), (5.23, -9.62), (5.23, -16.33),
           (.34, -16.33), (.34, -9.62)]


def fixture():
    building = {'name': 'SM_VK_HS_Warehouse_01_UPDATED',
                'transform': [1, 0, 0, 1, 5062.84, 2139.87],
                'origin_height_m': 36.45,
                'local_bounds_m': [-23.91, -16.33, -2, 23.91, 15.8, 12.62],
                'outlines': [[(x + 5062.84, z + 2139.87) for x, z in OUTLINE]]}
    points = [(x, -8.5, 6.36) for x in range(-16, 17, 4)]
    points += [(x, -5.9, 8.0) for x in range(-16, 16, 4)]
    points += [(x, 7, 6.87) for x in range(-16, 16, 4)]
    points += [(x, 3, 8.39) for x in range(-12, 12, 4)]
    points += [(0, -1.1, 10.44), (0, -3.2, 10.44),
               (.5, 7.8, .5), (-6, 7.8, .5)]
    names = ['01'] * 12 + ['02'] * 6 + ['03'] * 17
    sheets = [{'name': 'SM_Baltic_Roof_Sheet_' + name,
               'transform': [1, 0, 0, 1, 5062.84 + x, 2139.87 + z],
               'origin_height_m': 36.45 + y} for name, (x, z, y) in zip(names, points)]
    return [building] + sheets


def projected_area(faces):
    return unary_union([Polygon(face[:, [0, 2]]) for face in faces]).area


class FrostHallsTest(unittest.TestCase):
    def setUp(self):
        self.parts = fixture()
        self.walls = np.array([[[1, 2, 3], [1, 4, 3], [1, 4, 5]]], dtype='<f4')
        self.old = {'wall_0': self.walls, 'roof_0': np.empty((0, 3, 3), dtype='<f4')}

    def test_missing_roof_preserves_other_geometry_and_fills_main_span(self):
        self.assertTrue(frost_halls.matches('vikendi', self.parts))
        result = frost_halls.build(self.parts, self.old, None)
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(self.walls, result['wall_0'])
        faces = result['roof_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertGreater(projected_area(faces), 600)
        self.assertLess(projected_area(faces), 630)
        self.assertGreater(float(faces[:, :, 1].min()), 41)
        self.assertLess(float(faces[:, :, 1].max()), 47.2)
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                       faces[:, 2]-faces[:, 0]), axis=1) > 1e-5))

    def test_existing_roof_is_untouched(self):
        p = self.parts[0]
        x, z = p['transform'][4:]
        old = {**self.old, 'roof_0': np.array([[[x-17, 45, z-9], [x+17, 45, z-9],
                                                 [x+17, 45, z+8]]], dtype='<f4')}
        self.assertIsNone(frost_halls.build(self.parts, old, None))

    def test_protruding_walls_are_clipped_without_closing_a_door(self):
        x, z = self.parts[0]['transform'][4:]
        height = self.parts[0]['origin_height_m']
        faces = []
        for left, right, bottom in ((-4, -1, 0), (1, 4, 0), (-1, 1, 3)):
            a, b = (x + left, height + bottom, z + 4), (x + right, height + bottom, z + 4)
            c, d = (x + right, height + 11, z + 4), (x + left, height + 11, z + 4)
            faces.extend(((a, b, c), (a, c, d)))
        old = {**self.old, 'wall_0': np.asarray(faces, dtype='<f4')}
        result = frost_halls.build(self.parts, old, None)
        self.assertIsNotNone(result)
        walls = result['wall_0']
        fit = frost_halls._fit(self.parts, self.parts[0])
        ridge, peak, _, right = fit
        roof_at_wall = peak + (right - peak) * (4 - ridge) / (frost_halls.Z1 - ridge)
        self.assertLessEqual(float(walls[:, :, 1].max()), height + roof_at_wall + .001)
        door = Point(x, height + 1)
        self.assertFalse(any(Polygon(face[:, :2]).covers(door) for face in walls))
        self.assertTrue(np.all(np.linalg.norm(np.cross(walls[:, 1]-walls[:, 0],
                                                       walls[:, 2]-walls[:, 0]), axis=1) > 1e-5))

    def test_walls_outside_the_roof_are_untouched(self):
        x, z = self.parts[0]['transform'][4:]
        wall = np.array([[[x+20, 37, z], [x+20, 49, z], [x+22, 49, z]]], dtype='<f4')
        result = frost_halls.build(self.parts, {**self.old, 'wall_0': wall}, None)
        np.testing.assert_array_equal(wall, result['wall_0'])

    def test_crossing_roof_boundary_preserves_outside_wall(self):
        x, z = self.parts[0]['transform'][4:]
        y = self.parts[0]['origin_height_m']
        a, b = (x+16, y, z+4), (x+19, y, z+4)
        c, d = (x+19, y+11, z+4), (x+16, y+11, z+4)
        wall = np.array([[a, b, c], [a, c, d]], dtype='<f4')
        result = frost_halls.build(self.parts, {**self.old, 'wall_0': wall}, None)
        polygons = [Polygon(face[:, :2]) for face in result['wall_0']]
        self.assertTrue(any(poly.covers(Point(x+18, y+10)) for poly in polygons))
        self.assertFalse(any(poly.covers(Point(x+16.5, y+10)) for poly in polygons))

    def test_rotated_placement_uses_world_coordinates(self):
        angle = np.deg2rad(35)
        matrix = np.array([[np.cos(angle), np.sin(angle)],
                           [-np.sin(angle), np.cos(angle)]])
        origin = np.array(self.parts[0]['transform'][4:])
        for part in self.parts:
            t = part['transform']
            position = (np.array(t[4:]) - origin) @ matrix + origin
            part['transform'] = [*matrix.ravel(), *position]
        house = self.parts[0]
        house['outlines'] = [[tuple((np.array(point) - origin) @ matrix + origin)
                              for point in house['outlines'][0]]]
        result = frost_halls.build(self.parts, self.old, None)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(620, projected_area(result['roof_0']), delta=1)
        self.assertAlmostEqual(46.88, float(result['roof_0'][:, :, 1].max()), delta=.2)

    def test_mixed_or_wrong_map_does_not_match(self):
        self.assertFalse(frost_halls.matches('rondo', self.parts))
        self.assertFalse(frost_halls.matches('vikendi', self.parts + [
            {'name': 'SM_DO_Rack_01', 'transform': [1, 0, 0, 1, 5062, 2140]}]))
        self.assertFalse(frost_halls.matches('vikendi', self.parts[:-1]))

    def test_unverified_roof_fit_and_footprint_are_rejected(self):
        for part in self.parts[1:]:
            part['origin_height_m'] += 5
        self.assertIsNone(frost_halls.build(self.parts, self.old, None))
        self.parts = fixture()
        self.parts[0]['outlines'] = [[(0, 0), (1, 0), (1, 1), (0, 1)]]
        self.assertIsNone(frost_halls.build(self.parts, self.old, None))


if __name__ == '__main__':
    unittest.main()

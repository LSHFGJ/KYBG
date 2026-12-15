import copy
import unittest

import numpy as np

import field_tents


def parts_at(east=1362.64, south=2923.63):
    body = {'name': 'SM_VK_L_Tent_White', 'transform': [1, 0, 0, 1, east, south],
            'origin_height_m': 17.94, 'vertical_bounds_m': [17.96, 23.08],
            'local_bounds_m': [-4.74, -5, .02, 4.74, 5.01, 5.14],
            'roof_facets': [{'outlines': [[(east+x, south+z) for x, z in ring]]}
                for ring in [[(-4.5,-4.8),(-.1,-4.8),(-.1,4.8),(-4.5,4.8),(-4.5,-4.8)],
                             [(.1,-4.8),(4.5,-4.8),(4.5,4.8),(.1,4.8),(.1,-4.8)]]]}
    floor = {'name': 'SM_VK_HS_ItemSpot_Floor_01', 'transform': [1.6, 0, 0, 1.7, east, south], 'origin_height_m': 17.83}
    rack = {'name': 'SM_DO_Rack_01', 'transform': [0, .6, -.6, 0, east-4.03, south-3.84], 'origin_height_m': 19.29}
    lower = {**rack, 'origin_height_m': 18.03}
    return [rack, lower, floor, body]


class Field:
    def sample(self, east, south, *, raw=False):
        return 23.1 if raw else 17.91


class FieldTentTests(unittest.TestCase):
    def setUp(self):
        self.parts = parts_at()
        triangle = np.array([[[1358, 18, 2919], [1358, 23.08, 2919],
                              [1358, 23.08, 2928]]], dtype='<f4')
        self.old = {'wall_1': triangle, 'slab_0': triangle.copy()}

    def test_missing_roof_preserves_old_and_source_gap(self):
        self.assertTrue(field_tents.matches('vikendi', self.parts))
        result = field_tents.build(self.parts, self.old, Field())
        self.assertIsNotNone(result)
        for key, faces in self.old.items():
            np.testing.assert_array_equal(faces, result[key])
        roof = result['roof_0']
        self.assertEqual(np.dtype('<f4'), roof.dtype)
        self.assertAlmostEqual(23.08, float(roof[:, :, 1].max()), places=2)
        self.assertGreater(len(roof), 0)
        self.assertTrue(np.all(np.linalg.norm(np.cross(roof[:, 1]-roof[:, 0], roof[:, 2]-roof[:, 0]), axis=1) > 1e-6))
        self.assertTrue(all(not (tri[:, 0].min() < 1362.60 and tri[:, 0].max() > 1362.68) for tri in roof))

    def test_unknown_or_unsafe_cases_are_untouched(self):
        self.assertFalse(field_tents.matches('erangel', self.parts))
        self.assertFalse(field_tents.matches('vikendi', self.parts + self.parts))
        shifted = copy.deepcopy(self.parts)
        shifted[2]['transform'][4] += 5
        self.assertFalse(field_tents.matches('vikendi', shifted))
        self.assertIsNone(field_tents.build(self.parts, {**self.old, 'roof_0': self.old['wall_1']}, Field()))
        broken = copy.deepcopy(self.parts)
        broken[-1]['roof_facets'] = []
        self.assertIsNone(field_tents.build(broken, self.old, Field()))
        class WrongField(Field):
            def sample(self, east, south, *, raw=False):
                return 17.91
        self.assertIsNone(field_tents.build(self.parts, self.old, WrongField()))
        changed = copy.deepcopy(self.parts)
        changed[0]['origin_height_m'] += 2
        self.assertIsNone(field_tents.build(changed, self.old, Field()))

    def test_synthetic_location_and_existing_upper_face(self):
        parts = parts_at(50, 60)
        obstacle = np.array([[[48, 23.08, 59], [49, 23.08, 59],
                              [48, 23.08, 60]]], dtype='<f4')
        result = field_tents.build(parts, {'wall_1': obstacle}, Field())
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(obstacle, result['wall_1'])
        from shapely.geometry import Point, Polygon
        self.assertTrue(all(not Polygon(face[:, [0, 2]]).contains(Point(48.2, 59.2))
                            for face in result['roof_0']))


if __name__ == '__main__':
    unittest.main()

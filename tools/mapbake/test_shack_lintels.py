import unittest
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
import shack_lintels as subject


def part():
    return {'name': 'Summerland_Building_Shack_01',
            'transform': [1, 0, 0, 1, 10, 20], 'origin_height_m': 5.63,
            'local_bounds_m': [-3, -1.81, -4, 3, 2.2, 3.8],
            'roof_facets': [{'outlines': [[(7, 18), (8, 18), (8, 17),
                (12, 17), (12, 18), (13, 18), (13, 22), (12, 22),
                (12, 23), (8, 23), (8, 22), (7, 22)]]}]}


class ShackTest(unittest.TestCase):
    def test_source_roof_replaces_rectangle_keeps_walls(self):
        p = part()
        walls = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], dtype='<f4')
        old = {'wall_0': walls, 'roof_0': walls}
        result = subject.build([p], old, None)
        self.assertIs(result['wall_0'], walls)
        faces = result['roof_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        roof = unary_union([Polygon(t[:, [0, 2]]) for t in faces if Polygon(t[:, [0, 2]]).area > 1e-6])
        self.assertAlmostEqual(Polygon(p['roof_facets'][0]['outlines'][0]).area, roof.area, places=3)
        self.assertAlmostEqual(9.43, faces[:, :, 1].max(), places=4)
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]), axis=1) > 0))

    def test_unknown_groups_rejected(self):
        p = part()
        self.assertFalse(subject.matches('rondo', [p]))
        self.assertFalse(subject.matches('karakin', [p, p]))
        self.assertFalse(subject.matches('karakin', [{**p, 'transform': [0, 0, 0, 0, 0, 0]}]))
        self.assertIsNone(subject.build([{**p, 'local_bounds_m': [0]*6}], {'roof_0': np.ones((1,3,3))}, None))
        self.assertIsNone(subject.build([p], {}, None))

if __name__ == '__main__':
    unittest.main()

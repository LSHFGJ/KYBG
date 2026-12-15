import unittest
import numpy as np
from farm_frames import restore


class Field:
    def __init__(self, height=15.58):
        self.height = height

    def sample(self, east, south, *, raw=False):
        return self.height if raw else 9.5


def part():
    ring = [(0.25, -10.5), (5.5, -10.5), (5.5, -.3), (.25, -.3), (.25, -10.5)]
    segments = [[x-.07, z, x+.07, z] for x in (.32, 5.44)
                for z in (-.6, -3.82, -7.02, -10.22)]
    return {'name': 'SM_NE_Deco_Farm_Site_01', 'transform': [1, 0, 0, 1, 0, 0],
            'origin_height_m': 10., 'local_bounds_m': [-.02, -10.92, -2.28, 5.8, 0, 5.58],
            'vertical_bounds_m': [7.72, 15.58], 'sections': [{'segments': segments}],
            'roof_facets': [{'outlines': [ring]}]}


class FarmFramesTests(unittest.TestCase):
    def test_restores_roof_and_eight_columns(self):
        result = restore(part(), {}, Field())
        self.assertEqual({'roof_0', 'wall_0'}, set(result))
        self.assertEqual(96, len(result['wall_0']))
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            areas = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue(np.all(areas > 0))
        self.assertAlmostEqual(15.58, float(result['roof_0'][:, :, 1].max()), places=4)

    def test_rejects_conflicts_and_low_dsm(self):
        triangle = np.array([[[1, 11, -2], [2, 11, -2], [1, 12, -3]]], dtype='<f4')
        self.assertIsNone(restore(part(), {'wall_0': triangle}, Field()))
        self.assertIsNone(restore(part(), {}, Field(10)))
        p = part(); p['sections'] = []
        self.assertIsNone(restore(p, {}, Field()))
        p = part(); p['name'] = 'SM_Another_Frame'
        self.assertIsNone(restore(p, {}, Field()))

    def test_roof_hole_and_open_interior(self):
        p = part()
        p['roof_facets'][0]['outlines'].append(
            [(2, -6), (4, -6), (4, -4), (2, -4), (2, -6)])
        result = restore(p, {}, Field())
        roof = result['roof_0']
        centers = roof.mean(axis=1)
        inside = ((centers[:, 0] > 2.01) & (centers[:, 0] < 3.99) &
                  (centers[:, 2] > -5.99) & (centers[:, 2] < -4.01))
        self.assertFalse(inside.any())
        walls = result['wall_0']
        self.assertFalse(((walls[:, :, 0] > 1) & (walls[:, :, 0] < 4.5)).any())


if __name__ == '__main__':
    unittest.main()

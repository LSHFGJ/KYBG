import unittest

import numpy as np

from viaduct import EXTRA_NAMES, restore


class Field:
    def __init__(self, height=4.):
        self.height = height

    def sample(self, east, south, *, raw=False):
        return np.full_like(np.asarray(east, dtype=float), self.height)


def part():
    return {'name': 'SM_Overpass_Steel_Support_01',
            'transform': [1., 0., 0., 1., 653.44, 829.06],
            'origin_height_m': 16.55,
            'vertical_bounds_m': [14.13, 18.92],
            'local_bounds_m': [-1.1, -8., -2.42, .15, 8., 2.37]}


class ViaductTest(unittest.TestCase):
    def test_missing_support_stays_at_source_height(self):
        self.assertIn(part()['name'], EXTRA_NAMES)
        result = restore(part(), {}, Field())
        faces = result['wall_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertEqual((3, 3), faces.shape[1:])
        self.assertAlmostEqual(14.13, faces[:, :, 1].min(), places=3)
        self.assertAlmostEqual(18.92, faces[:, :, 1].max(), places=3)
        self.assertGreaterEqual(faces[:, :, 0].min(), 652.34)
        self.assertLessEqual(faces[:, :, 0].max(), 653.60)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue(np.all(area > 0))
        self.assertIsNone(restore(part(), result, Field()))

    def test_rotation_and_scale_preserve_projection(self):
        p = part()
        p['transform'] = [0., -1., .8, 0., 673.57, 972.51]
        result = restore(p, {}, Field())['wall_0']
        self.assertAlmostEqual(667.17, result[:, :, 0].min(), places=3)
        self.assertAlmostEqual(679.97, result[:, :, 0].max(), places=3)
        self.assertAlmostEqual(18.92, result[:, :, 1].max(), places=3)

    def test_existing_pier_and_buried_support_are_untouched(self):
        # A pre-existing pillar enters the beam's volume.
        existing = np.array([[[652.9, 14., 828.], [653.1, 15., 828.],
                              [653., 15., 830.]]], dtype='<f4')
        self.assertIsNone(restore(part(), {'wall_0': existing}, Field()))
        self.assertIsNone(restore(part(), {}, Field(15.)))
        self.assertIsNone(restore(part(), {}, None))

    def test_unrecognized_and_invalid_parts(self):
        p = part()
        p['name'] = 'unrelated'
        self.assertIsNone(restore(p, {}, Field()))
        p = part()
        p['transform'][0] = 0
        self.assertIsNone(restore(p, {}, Field()))
        p = part()
        p['local_bounds_m'][5] += 1
        self.assertIsNone(restore(p, {}, Field()))


if __name__ == '__main__':
    unittest.main()

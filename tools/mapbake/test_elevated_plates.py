import unittest
import numpy as np
import elevated_plates as plates


class Field:
    def __init__(self, height=0):
        self.height = height

    def sample(self, x, y, *, raw=False):
        return np.full(np.shape(x), self.height)


def part():
    return {'name': 'Heaven_ConcreteSlab_01',
            'transform': [.194, .121, -.168, .269, 539.19, 4.68],
            'origin_height_m': 9.22, 'vertical_bounds_m': [9.27, 9.53],
            'local_bounds_m': [-15.05, -14.87, .05, 15.05, 14.86, .31],
            'outlines': [[(538.76846, -1.14108), (535.5059, 4.0829),
                          (541.3453, 7.725), (544.60786, 2.50102)],
                         [(539.61322, 10.49839), (541.3453, 7.725),
                          (535.5059, 4.0829), (533.77382, 6.85629)]]}


class ElevatedPlatesTest(unittest.TestCase):
    def test_missing_platform(self):
        result = plates.restore(part(), {}, Field())
        faces = result['deck_0']
        self.assertEqual('<f4', faces.dtype.str)
        self.assertAlmostEqual(9.27, float(faces[:, :, 1].min()), places=2)
        self.assertAlmostEqual(9.53, float(faces[:, :, 1].max()), places=2)
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 1e-6))
        self.assertIsNone(plates.restore(part(), result, Field()))

    def test_existing_buried_invalid(self):
        self.assertIsNone(plates.restore(part(), {}, Field(9.3)))
        self.assertIsNone(plates.restore(part(), {}, None))
        p = part(); p['name'] = 'other'
        self.assertIsNone(plates.restore(p, {}, Field()))
        p = part(); p['local_bounds_m'][0] = -30
        self.assertIsNone(plates.restore(p, {}, Field()))

    def test_column_contact_does_not_hide_plate(self):
        face = np.array([[[539, 9.34, 4], [540, 9.34, 4], [539, 9.34, 5]]])
        self.assertIsNotNone(plates.restore(part(), {'wall_0': face}, Field()))

    def test_existing_plate_bottom(self):
        face = np.array([[[535, 9.27, 0], [545, 9.27, 0], [535, 9.27, 11]]])
        self.assertIsNone(plates.restore(part(), {'roof_1': face}, Field()))


if __name__ == '__main__':
    unittest.main()

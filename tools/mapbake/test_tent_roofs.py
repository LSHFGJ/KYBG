import unittest
import numpy as np
import tent_roofs

class Field:
    def sample(self, east, south, *, raw=False):
        return 10.08

class TentTests(unittest.TestCase):
    def setUp(self):
        self.part = {'name': 'SM_Tiger_AirPort_tent_01',
                     'transform': [.8948, -.0968, .1075, .9942, 3905.67, 6695.27],
                     'local_bounds_m': [-10.62, -9.11, -3.1, 10.6, 9.08, 5.06],
                     'origin_height_m': 10.18}
        tri = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], dtype='<f4')
        self.old = {name: tri for name in ('wall_-1', 'wall_0', 'wall_1', 'slab_-1', 'slab_0', 'slab_1')}

    def test_missing_roof_restored_with_grounded_supports(self):
        self.assertTrue(tent_roofs.matches('taego', [self.part]))
        result = tent_roofs.build([self.part], self.old, Field())
        self.assertIsNotNone(result)
        roof = result['roof_0']
        self.assertAlmostEqual(15.24, float(roof[:, :, 1].max()), places=2)
        self.assertAlmostEqual(13.08, float(roof[:, :, 1].min()), places=2)
        self.assertAlmostEqual(10.05, float(result['wall_0'][:, :, 1].min()), places=2)
        for tris in result.values():
            self.assertEqual(np.dtype('<f4'), tris.dtype)
            self.assertTrue(np.all(np.linalg.norm(np.cross(tris[:, 1]-tris[:, 0], tris[:, 2]-tris[:, 0]), axis=1) > 1e-6))

    def test_unknown_groups_and_existing_roof_rejected(self):
        self.assertFalse(tent_roofs.matches('deston', [self.part]))
        self.assertFalse(tent_roofs.matches('taego', [self.part, self.part]))
        self.assertIsNone(tent_roofs.build([self.part], {**self.old, 'roof_0': self.old['wall_0']}, Field()))
        class HighField(Field):
            def sample(self, east, south, *, raw=False): return 15.0
        self.assertIsNone(tent_roofs.build([self.part], self.old, HighField()))

if __name__ == '__main__':
    unittest.main()

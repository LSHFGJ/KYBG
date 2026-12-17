import unittest
import numpy as np
import rural_houses


class RuralHousesTest(unittest.TestCase):
    def setUp(self):
        self.body = {'name': 'SM_NE_HS_House_01_M_Out',
                     'transform': [1, 0, 0, 1, 100, 200],
                     'origin_height_m': 3.74,
                     'local_bounds_m': [-13.48, -8.26, -1.84, 11.21, 4.24, 5.97]}
        self.parts = [self.body] + [
            {'name': 'SM_NE_Roof_Deco02', 'transform': [1, 0, 0, 1, 100, 200]}
            for _ in range(30)] + [
            {'name': 'SM_NE_wall_3x3_02', 'transform': [1, 0, 0, 1, 100, 200]}]
        self.old = {'roof_1': np.array([[[86.52, 9.73, 191.74],
                         [111.21, 9.73, 191.74], [111.21, 9.73, 204.24]],
                         [[86.52, 9.73, 191.74], [111.21, 9.73, 204.24],
                          [86.52, 9.73, 204.24]]], dtype='<f4'),
                    'slab_0': np.ones((1, 3, 3), dtype='<f4')}

    def test_roof_is_pitched_without_altering_other_layers(self):
        self.assertTrue(rural_houses.matches('rondo', self.parts))
        result = rural_houses.build(self.parts, self.old, None)
        heights = result['roof_1'][:, :, 1]
        self.assertGreater(float(np.ptp(heights)), 2.0)
        self.assertLessEqual(float(heights.max()), 9.731)
        np.testing.assert_array_equal(self.old['slab_0'], result['slab_0'])
        area = np.cross(result['roof_1'][:, 1]-result['roof_1'][:, 0],
                        result['roof_1'][:, 2]-result['roof_1'][:, 0])
        self.assertTrue(np.all(np.linalg.norm(area, axis=1) > 1e-6))

    def test_rejects_mixed_groups_and_unexpected_geometry(self):
        self.assertFalse(rural_houses.matches('erangel', self.parts))
        self.assertFalse(rural_houses.matches('rondo', self.parts + [
            {'name': 'unknown', 'transform': [1, 0, 0, 1, 100, 200]}]))
        bad = dict(self.old, roof_1=self.old['roof_1'] * 2)
        self.assertIsNone(rural_houses.build(self.parts, bad, None))


if __name__ == '__main__':
    unittest.main()

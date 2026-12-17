import unittest

import numpy as np

import farm_sheds as sheds


def sample():
    return [
        {'name': 'SM_NE_HS_Roof_01', 'transform': [1.2, 0, 0, 1, 1373.42, 6942.99],
         'origin_height_m': 13.91, 'local_bounds_m': [-3.03, .03, -2.71, 3.03, 3.96, 4.86]},
        {'name': 'SM_NE_HS_Warehouse_02_S', 'transform': [1, 0, 0, 1, 1369.92, 6939.99],
         'origin_height_m': 13.55, 'local_bounds_m': [-7.1, -3.1, -2.81, 7.1, 3.1, 5.35]},
        {'name': 'SM_RO_UnderGround_01', 'transform': [0, -1.17, 1.188, .006, 1371.63, 6943.27],
         'origin_height_m': 13.55, 'local_bounds_m': [-8.68, -4.58, -2.56, 3.97, .38, 0]},
    ]


class FarmSheds(unittest.TestCase):
    def test_only_reviewed_family_matches(self):
        parts = sample()
        brief = [{k: p[k] for k in ('name', 'transform')} for p in parts]
        self.assertTrue(sheds.matches('rondo', brief))
        self.assertFalse(sheds.matches('taego', brief))
        self.assertFalse(sheds.matches('rondo', brief + [brief[0]]))
        moved = [dict(p) for p in brief]
        moved[0]['transform'] = [1.2, 0, 0, 1, 1378, 6942.99]
        self.assertFalse(sheds.matches('rondo', moved))

    def test_roof_replaces_spurious_sloping_volume_and_keeps_walls(self):
        old_roof = np.array([[[1369.832, 11.2, 6943.02], [1377, 18.9, 6943.02],
                              [1377, 18.9, 6946.95]]], dtype='<f4')
        walls = np.array([[[1362.82, 14.23, 6937], [1363, 14.23, 6937],
                           [1363, 16.28, 6937]]], dtype='<f4')
        old = {'roof_1': old_roof, 'wall_0': walls, 'slab_0': walls}
        new = sheds.build(sample(), old, None)
        self.assertNotIn('roof_1', new)
        self.assertIs(walls, new['wall_0'])
        self.assertIs(walls, new['slab_0'])
        roof = new['roof_0']
        self.assertEqual(np.dtype('<f4'), roof.dtype)
        self.assertAlmostEqual(18.9, float(roof[:, :, 1].max()), places=2)
        self.assertGreater(float(roof[:, :, 1].min()), 18.5)
        self.assertAlmostEqual(1362.82, float(roof[:, :, 0].min()), places=2)
        self.assertAlmostEqual(6946.95, float(roof[:, :, 2].max()), places=2)
        cross = np.cross(roof[:, 1]-roof[:, 0], roof[:, 2]-roof[:, 0])
        self.assertTrue(np.all(np.any(cross != 0, axis=1)))

    def test_bad_source_dimensions_or_heights_leave_group_untouched(self):
        parts = sample()
        parts[0]['origin_height_m'] += 1
        self.assertIsNone(sheds.build(parts, {'roof_1': np.ones((1, 3, 3))}, None))
        parts = sample()
        parts[1]['local_bounds_m'][3] += 1
        self.assertIsNone(sheds.build(parts, {'roof_1': np.ones((1, 3, 3))}, None))
        self.assertIsNone(sheds.build(sample(), {'roof_0': np.ones((1, 3, 3))}, None))

    def test_rotated_family_preserves_world_placement(self):
        parts = sample()
        for part in parts:
            a, b, c, d, east, south = part['transform']
            part['transform'] = [-a, -b, -c, -d, 3000-east, 8000-south]
        self.assertTrue(sheds.matches('rondo', parts))
        roof = sheds.build(parts, {'roof_1': np.ones((1, 3, 3))}, None)['roof_0']
        self.assertAlmostEqual(3000-1377.056, float(roof[:, :, 0].min()), places=2)
        self.assertAlmostEqual(8000-6936.89, float(roof[:, :, 2].max()), places=2)


if __name__ == '__main__':
    unittest.main()

import unittest

import numpy as np

import town_caps as caps


class TownCapsTest(unittest.TestCase):
    def parts(self):
        transform = [1, 0, 0, 1, 3123.89, 2683.58]
        parts = []
        for name, count in caps.NAMES.items():
            for _ in range(count):
                parts.append({'name': name, 'transform': transform,
                              'origin_height_m': 30.88 if name == caps.TRIM + '01' else 22.97,
                              'local_bounds_m': list(caps.BOUNDS)})
        return parts

    def test_restores_roof_and_preserves_existing_geometry(self):
        old = {'roof_0': np.array([[[0, 0, 0], [1, 0, 0], [0, 0, 1]]], dtype='<f4'),
               'wall_0': np.ones((1, 3, 3), dtype='<f4')}
        result = caps.build(self.parts(), old, None)
        np.testing.assert_array_equal(old['roof_0'], result['roof_0'][:1])
        self.assertIs(old['wall_0'], result['wall_0'])
        roof = result['roof_0'][1:]
        self.assertEqual(np.dtype('<f4'), roof.dtype)
        self.assertTrue(np.all(np.linalg.norm(np.cross(roof[:, 1]-roof[:, 0], roof[:, 2]-roof[:, 0]), axis=1) > 0))
        self.assertAlmostEqual(31.10, float(roof[:, :, 1].max()), places=2)

    def test_rejects_other_map_mixed_group_and_bad_bounds(self):
        parts = self.parts()
        self.assertFalse(caps.matches('rondo', parts))
        self.assertFalse(caps.matches('taego', parts + [{'name': 'SM_Tiger_Town_07', 'transform': [1, 0, 0, 1, 0, 0]}]))
        parts[0]['local_bounds_m'] = [0] * 6
        self.assertIsNone(caps.build(parts, {}, None))


if __name__ == '__main__':
    unittest.main()

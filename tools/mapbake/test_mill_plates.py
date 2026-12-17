import unittest
from collections import Counter

import numpy as np

import mill_plates


def parts():
    counts = Counter({"Heaven_SteelCoil_01": 33, "Heaven_SteelCoil_02": 21,
                      "Heaven_MachineClaw_01": 2, "Heaven_Mill_05": 1,
                      "Heaven_Mill_05_Addon": 1})
    return [{"name": name, "transform": [0.5, 0.866, -0.866, 0.5, 392.26, 634.19]}
            for name, count in counts.items() for _ in range(count)]


def slab(height):
    return np.array([[[0, height, 0], [1, height - .22, 0], [0, height, 1]]], dtype='<f4')


class MillPlatesTest(unittest.TestCase):
    def test_remove_only_unsupported_levels(self):
        old = {f'slab_{i}': slab(h) for i, h in enumerate(
            [14.56, 19.66, 22.77, 23.87, 26.5, 28.6, 32.6])}
        old['wall_0'] = slab(20)
        old['roof_6'] = slab(40.38)
        result = mill_plates.build(parts(), old, None)
        self.assertEqual({'slab_0', 'slab_4', 'slab_5', 'slab_6', 'wall_0', 'roof_6'}, set(result))
        for key in result:
            np.testing.assert_array_equal(old[key], result[key])

    def test_reject_unknown_group_and_unexpected_geometry(self):
        p = parts()
        self.assertTrue(mill_plates.matches('haven', p))
        self.assertFalse(mill_plates.matches('rondo', p))
        self.assertFalse(mill_plates.matches('haven', p[:-1]))
        p[-1]['transform'] = [1, 0, 0, 1, 0, 0]
        self.assertFalse(mill_plates.matches('haven', p))
        self.assertIsNone(mill_plates.build(parts(), {'slab_1': slab(100)}, None))


if __name__ == '__main__':
    unittest.main()

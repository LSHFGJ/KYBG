import unittest
from unittest.mock import patch

import numpy as np
import joined_bungalows as j


def fixture():
    parts = []
    def add(name, x, z, *, direction=1):
        parts.append({'name': name, 'transform': [0, direction, -direction, 0, x, z]})
    add(j.HAY, 0, 0)
    add(j.HAY, 9, 0, direction=-1)
    for z in (-2.4, -1.2, -.6, .6, 1.2, 2.4):
        for x in (0, 2.4, 4.8, 7.2):
            add(j.MODULE, x, z, direction=1 if z < 0 else -1)
    for x in range(5):
        add(j.MODULE, x, 4)
    for x in range(3):
        add(j.END, x, 4)
    return parts


class JoinedTests(unittest.TestCase):
    def test_split_and_preserve_other_layer(self):
        parts = fixture()
        self.assertTrue(j.matches('sanhok', parts))
        roof = np.ones((1, 3, 3))
        wall = np.zeros((1, 3, 3))
        with patch.object(j.thatch, 'build', return_value={'roof_0': roof}) as build:
            result = j.build(parts, {'wall_0': wall}, None)
        self.assertEqual(26, len(build.call_args.args[0]))
        self.assertIs(wall, result['wall_0'])
        self.assertIs(roof, result['roof_0'])

    def test_reject_mixed_missing_and_existing_roof(self):
        parts = fixture()
        self.assertFalse(j.matches('rondo', parts))
        self.assertFalse(j.matches('sanhok', parts[:-1]))
        parts[2]['transform'][5] = 4
        self.assertFalse(j.matches('sanhok', parts))
        self.assertIsNone(j.build(fixture(), {'roof_1': np.ones((1, 3, 3))}, None))

    def test_failed_surface_check_is_not_replaced(self):
        with patch.object(j.thatch, 'build', return_value=None):
            self.assertIsNone(j.build(fixture(), {}, None))


if __name__ == '__main__':
    unittest.main()

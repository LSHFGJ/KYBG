import unittest
import numpy as np
import desert_storeys as subject


def fixture():
    t = [1., 0., 0., 1., 2455.66, 1374.99]
    parts = [dict(name=n, transform=t[:], origin_height_m=49.59)
             for n in subject.MAIN]
    parts += [dict(name='Beam_d', transform=t[:], origin_height_m=60.77)] * 8
    parts += [dict(name='Column02', transform=t[:], origin_height_m=61.13)] * 6
    old = {}
    for key, (count, height) in subject.FALSE_SLABS.items():
        triangle = [[2455., height + 49.59, 1374.],
                    [2456., height + 49.59, 1374.],
                    [2455., height + 49.59, 1375.]]
        old[key] = np.tile(np.array(triangle, dtype='<f4'), (count, 1, 1))
    old['slab_0'] = old['slab_2'][:1].copy()
    old['slab_1'] = old['slab_2'][:1].copy()
    old['wall_0'] = np.zeros((1, 3, 3), dtype='<f4')
    return parts, old


class StoreysTest(unittest.TestCase):
    def test_remove_false_planes_and_preserve_walls(self):
        parts, old = fixture()
        self.assertTrue(subject.matches('miramar', parts))
        result = subject.build(parts, old, None)
        self.assertEqual({'slab_0', 'slab_1', 'wall_0'}, set(result))
        for key in result:
            self.assertIs(old[key], result[key])

    def test_reject_mixed_map_misaligned_and_unknown_geometry(self):
        parts, old = fixture()
        self.assertFalse(subject.matches('rondo', parts))
        self.assertFalse(subject.matches('miramar', parts + [dict(name='RadioTower', transform=parts[0]['transform'])]))
        parts[1]['transform'][4] += 1
        self.assertFalse(subject.matches('miramar', parts))
        parts, old = fixture()
        old['slab_2'] = old['slab_2'][:-1]
        self.assertIsNone(subject.build(parts, old, None))

if __name__ == '__main__':
    unittest.main()

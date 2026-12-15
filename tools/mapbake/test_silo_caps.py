import unittest

import numpy as np

import silo_caps
from survey import heights


def fixture():
    parts = []
    def add(name, *, x=0, z=0, y=0, bounds=None):
        parts.append(dict(name=name, transform=[1, 0, 0, 1, x, z],
                          origin_height_m=y, local_bounds_m=bounds))
    add('SilverMsilo_Ground', y=37.14, bounds=[-15.76, -24.3, -3, 15.83, 24.21, 1.38])
    for name, x, z, y, top in [('e', -9.71, 1.11, 41.10, 5.12),
                                ('e', 4.21, -13.71, 41.05, 5.12),
                                ('f', 5.45, 1.96, 41.21, 8.79),
                                ('f', 2.8, 17.63, 41.21, 8.79)]:
        add('SilverMsilo_' + name, x=x, z=z, y=y, bounds=[-6.05, -6.05, 0, 6.05, 6.05, top])
    for suffix, count in [('a', 4), ('b', 17), ('b_No_under', 2), ('c', 16)]:
        for _ in range(count):
            add('SM_Lynx_SilverM_MetalBeam_' + suffix)
    roof = np.tile(np.array([[[-16, 50.02, -24], [16, 50.02, -24], [16, 50.02, 24]],
                             [[-16, 50.02, -24], [16, 50.02, 24], [-16, 50.02, 24]]],
                            dtype='<f4'), (40, 1, 1))
    roof[0, 0, 1] = 49.70
    wall = np.array([[[0, 1, 0], [1, 1, 0], [0, 2, 0]]], dtype='<f4')
    return parts, {'roof_6': roof, 'wall_0': wall}


class SiloTests(unittest.TestCase):
    def test_cap_is_per_silo_and_preserves_walls(self):
        parts, old = fixture()
        result = silo_caps.build(parts, old, None)
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(old['wall_0'], result['wall_0'])
        self.assertNotIn('roof_6', result)
        points = np.array([[-9.71, 1.11], [4.21, -13.71], [5.45, 1.96], [0, 0]])
        hits = heights(result['roof_0'], points)
        np.testing.assert_allclose(hits[:2], [46.22, 46.17], atol=.01)
        self.assertTrue(np.isneginf(hits[2:]).all())
        faces = result['roof_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                   faces[:, 2]-faces[:, 0]), axis=1) > 0).all())

    def test_rejects_mixed_or_unfamiliar_groups(self):
        parts, old = fixture()
        self.assertTrue(silo_caps.matches('miramar', parts))
        self.assertFalse(silo_caps.matches('erangel', parts))
        self.assertFalse(silo_caps.matches('miramar', parts[:2]))
        self.assertFalse(silo_caps.matches('miramar', parts + [dict(name='catwalk', transform=[1, 0, 0, 1, 0, 0])]))
        parts[1]['transform'][4] += 3
        self.assertFalse(silo_caps.matches('miramar', parts))

    def test_unexpected_old_geometry_is_untouched(self):
        parts, old = fixture()
        old['roof_0'] = old['roof_6'][:1]
        self.assertIsNone(silo_caps.build(parts, old, None))
        del old['roof_0']
        old['roof_6'] = old['roof_6'][:1]
        self.assertIsNone(silo_caps.build(parts, old, None))

    def test_rotated_layout_and_foreign_roof(self):
        parts, old = fixture()
        rotation = np.array([[0., -1.], [1., 0.]])
        for p in parts:
            t = np.asarray(p['transform'], dtype=float)
            p['transform'] = [*rotation.ravel(), *(t[4:] @ rotation + [100, 200])]
        old['roof_6'][:, :, [0, 2]] = old['roof_6'][:, :, [0, 2]] @ rotation + [100, 200]
        self.assertTrue(silo_caps.matches('miramar', parts))
        self.assertIsNotNone(silo_caps.build(parts, old, None))
        old['roof_6'][:, :, 0] += 100
        self.assertIsNone(silo_caps.build(parts, old, None))


if __name__ == '__main__':
    unittest.main()

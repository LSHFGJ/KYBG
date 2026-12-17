import copy
import unittest

import numpy as np
from tiger_frames import build, matches


class Ground:
    def sample(self, east, south, *, raw=False):
        return 2.95


def sample():
    return {'name': 'SM_Tiger_Crane_02',
            'transform': [-.342, -.9397, .9397, -.342, 6155.12, 1430.98],
            'origin_height_m': 2.69,
            'local_bounds_m': [-1.88, -3.31, 1.31, 2.94, 15.37, 9.13],
            'vertical_bounds_m': [4., 11.82]}


class TigerFramesTests(unittest.TestCase):
    def test_source_solid_becomes_bounded_open_structure(self):
        part = sample()
        self.assertTrue(matches('taego', [part]))
        old = {'slab_0': np.ones((1, 3, 3), dtype='<f4')}
        result = build([part], old, Ground())
        self.assertEqual({'wall_0'}, set(result))
        faces = result['wall_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertGreater(len(faces), 0)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                       faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue(np.all(area > 1e-5))
        self.assertAlmostEqual(2.92, faces[:, :, 1].min(), places=2)
        self.assertLessEqual(faces[:, :, 1].max(), 11.82)
        t = part['transform']
        local = (faces[:, :, (0, 2)] - np.array(t[4:])) @ np.linalg.inv(
            np.array([[t[0], t[1]], [t[2], t[3]]]))
        self.assertGreaterEqual(local[:, :, 0].min(), -1.88)
        self.assertLessEqual(local[:, :, 0].max(), 2.94)
        self.assertGreaterEqual(local[:, :, 1].min(), -3.31)
        self.assertLessEqual(local[:, :, 1].max(), 15.37)
        # The space underneath the jib is clear at pedestrian height.
        at_jib = (local[:, :, 1].min(axis=1) < 8) & (local[:, :, 1].max(axis=1) > 5)
        self.assertTrue(np.all(faces[at_jib, :, 1] > part['origin_height_m'] + 3))
        self.assertEqual(1, len(old['slab_0']))

    def test_all_feet_and_jib_root_are_connected(self):
        part = sample()
        faces = build([part], {}, Ground())['wall_0']
        t = part['transform']
        local = (faces[:, :, (0, 2)] - np.array(t[4:])) @ np.linalg.inv(
            np.array([[t[0], t[1]], [t[2], t[3]]]))
        for x in (-.5, .2):
            for z in (-1., 2.9):
                near = ((abs(local[:, :, 0] - x) < .12) &
                        (abs(local[:, :, 1] - z) < .12))
                self.assertLess(faces[:, :, 1][near].min(), 2.96)
        # One top crossbar spans both support posts and both jib chords.
        bars = local.reshape(-1, 12, 3, 2)
        bar_y = faces[:, :, 1].reshape(-1, 12, 3)
        crossbar = ((bars[:, :, :, 0].min(axis=(1, 2)) < -.49) &
                    (bars[:, :, :, 0].max(axis=(1, 2)) > .19) &
                    (abs(bars[:, :, :, 1].mean(axis=(1, 2))-2.9) < .12) &
                    (abs(bar_y.mean(axis=(1, 2))-(2.69+6.7)) < .12))
        self.assertTrue(crossbar.any())

    def test_rejects_other_maps_mixed_and_invalid_transforms(self):
        part = sample()
        self.assertFalse(matches('rondo', [part]))
        self.assertFalse(matches('taego', [part, {'name': 'SM_Tiger_Forklift1'}]))
        bad = copy.deepcopy(part)
        bad['transform'][0] = 4
        self.assertFalse(matches('taego', [bad]))
        bad = copy.deepcopy(part)
        bad['local_bounds_m'][5] = 0
        self.assertIsNone(build([bad], {}, Ground()))
        self.assertIsNone(build([part], {}, None))


if __name__ == '__main__':
    unittest.main()

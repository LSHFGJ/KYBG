import unittest

import numpy as np

import dock_frames as frames


def part(name, transform, height=4.52):
    return {'name': name, 'transform': transform, 'origin_height_m': height,
            'local_bounds_m': frames.BOUNDS[name][:]}


class DockFrameTest(unittest.TestCase):
    def test_matching_is_conservative(self):
        t = [1, 0, 0, 1, 902.71, 476.39]
        single = {'name': 'SM_Heaven_Crane_02', 'transform': t}
        self.assertTrue(frames.matches('haven', [single]))
        self.assertTrue(frames.matches('deston', [single]))
        self.assertFalse(frames.matches('other', [single]))
        self.assertFalse(frames.matches('haven', [single, {'name': 'wall', 'transform': t}]))
        pair = [{'name': frames.BASE, 'transform': t}, {'name': frames.TOP, 'transform': t}]
        self.assertTrue(frames.matches('haven', pair))
        self.assertFalse(frames.matches('deston', pair))
        pair[1] = {'name': frames.TOP, 'transform': [1, 0, 0, 1, 903, 476.39]}
        self.assertFalse(frames.matches('haven', pair))
        self.assertFalse(frames.matches('haven', [{'name': single['name'], 'transform': [0]*6}]))

    def test_real_dock_pair_dimensions_rotation_and_triangles(self):
        # Haven tile 3_2/b/79,80: the boom has its own rotation.
        base = part(frames.BASE, [.906, -.423, .423, .906, 902.71, 476.39])
        top = part(frames.TOP, [-.574, -.819, .819, -.574, 902.71, 476.39])
        faces = frames.build([base, top])['wall_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertGreater(len(faces), 100)
        self.assertGreater(float(faces[:, :, 1].max()), 47.0)
        self.assertLess(float(faces[:, :, 1].max()), 48.0)
        # Negative local x under the top's rotation points east and south.
        self.assertGreater(float(faces[:, :, 0].max()), 912)
        self.assertGreater(float(faces[:, :, 2].max()), 490)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue(np.all(area > 1e-6))

    def test_heaven_actual_bounds_and_bad_dimensions(self):
        model = part('SM_Heaven_Crane_02', [.989, .148, -.148, .989, 580.99, 882.55], 4.73)
        faces = frames.build([model])['wall_0']
        self.assertAlmostEqual(13.86, float(faces[:, :, 1].max()), delta=.5)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue(np.all(area > 1e-6))
        model['local_bounds_m'][5] = 50
        with self.assertRaises(ValueError):
            frames.build([model])


if __name__ == '__main__':
    unittest.main()

import copy
import unittest

import numpy as np
from city_cranes import build, matches


# Deston 10_5, copied from packed source instances and model bounds.
ROWS = [
    ('Arm', [.029, -.999, .999, .03, 2697.78, 1417.39], 42.19,
     [-3.15, -16.07, -1.31, 3.87, 52.54, 13.68]),
    ('Base', [.029, -.999, .999, .03, 2696.49, 1418.05], 5.19,
     [-7.75, -7.67, -.01, 7.68, 7.76, 5.76]),
    ('Lift', [.029, -.999, .999, .03, 2715.3, 1418.07], 43.46,
     [-2.24, -3.98, -7.31, 2.24, 3.94, 2.76]),
    ('Tower', [.029, -.999, .999, .03, 2696.49, 1418.05], 5.19,
     [-3.16, -2.58, 5.47, 2.53, 2.58, 37.21]),
]


def parts():
    return [dict(name='SM_Crane_'+name, transform=t[:], origin_height_m=y,
                 local_bounds_m=bounds[:]) for name, t, y, bounds in ROWS]


class CityCraneTests(unittest.TestCase):
    def test_source_group_has_open_frame_and_valid_triangles(self):
        group = parts()
        self.assertTrue(matches('deston', group))
        old = {'slab_3': np.ones((1, 3, 3), dtype='<f4')}
        result = build(group, old)
        self.assertEqual({'wall_0'}, set(result))
        faces = result['wall_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertGreater(len(faces), 0)
        self.assertEqual((3, 3), faces.shape[1:])
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                       faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue(np.all(area > 1e-5))
        self.assertAlmostEqual(55.87, faces[:, :, 1].max(), delta=.5)
        center = faces.mean(axis=1)
        inside = ((abs(center[:, 0]-2696.49) < 1) &
                  (abs(center[:, 2]-1418.05) < 1) &
                  (center[:, 1] > 15) & (center[:, 1] < 36))
        self.assertFalse(inside.any())
        self.assertEqual(1, len(old['slab_3']))

    def test_rejects_mixed_incomplete_wrong_map_and_scaled(self):
        group = parts()
        self.assertFalse(matches('erangel', group))
        self.assertFalse(matches('deston', group[:-1]))
        self.assertFalse(matches('deston', group+[dict(name='building')]))
        bad = copy.deepcopy(group)
        bad[-1]['transform'][:4] = [0, 0, 0, 0]
        self.assertFalse(matches('deston', bad))
        bad = copy.deepcopy(group)
        bad[1]['transform'][4] += 2
        self.assertFalse(matches('deston', bad))


if __name__ == '__main__':
    unittest.main()

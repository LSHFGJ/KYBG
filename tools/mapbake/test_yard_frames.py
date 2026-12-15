import copy
import unittest

import numpy as np
from yard_frames import PREFIX, build, matches


# Erangel 24_23, source model bounds and instance transforms in metres.
ROWS = [
    ('01', [.655, .756, -.756, .655, 6167.03, 5969.93], -.23,
     [-9.62, -18.57, 0, -6.14, 18.54, 26.51]),
    ('01', [-.655, -.756, .756, -.655, 6166.73, 5969.54], -.23,
     [-9.62, -18.57, 0, -6.14, 18.54, 26.51]),
    ('02', [.655, .756, .756, -.655, 6153.96, 5975.81], -.23,
     [-2.54, -4.08, 0, 10.24, .01, 20.4]),
    ('02', [.655, .756, -.756, .655, 6174.79, 5957.86], -.14,
     [-2.54, -4.08, 0, 10.24, .01, 20.4]),
    ('03', [.655, .756, -.756, .655, 6159.1, 5982.05], 18.62,
     [0, -8.38, -.5, 8.64, 6.38, 7.69]),
    ('03', [.655, .756, .756, -.655, 6180.19, 5963.86], 18.61,
     [0, -8.38, -.5, 8.64, 6.38, 7.69]),
    ('04', [.653, .757, -.757, .653, 6167.05, 5969.96], -.19,
     [-6.7, -5.23, 14.01, 6.21, 5.17, 26.51]),
]


def parts():
    return [dict(name=PREFIX+name, transform=transform[:], origin_height_m=height,
                 local_bounds_m=bounds[:]) for name, transform, height, bounds in ROWS]


class YardFrameTests(unittest.TestCase):
    def test_real_group_open_frame_and_geometry(self):
        group = parts()
        self.assertTrue(matches('erangel', group))
        triangles = build(group)['wall_0']
        self.assertEqual(np.dtype('<f4'), triangles.dtype)
        self.assertEqual((3, 3), triangles.shape[1:])
        self.assertGreater(len(triangles), 0)
        area = np.linalg.norm(np.cross(triangles[:, 1]-triangles[:, 0],
                                       triangles[:, 2]-triangles[:, 0]), axis=1)
        self.assertTrue(np.all(area > 1e-5))
        self.assertAlmostEqual(26.32, triangles[:, :, 1].max(), delta=.5)
        # The central opening is not filled by vertical wall triangles.
        center = triangles.mean(axis=1)
        opening = ((abs(center[:, 0]-6167.05) < 3) &
                   (abs(center[:, 2]-5969.96) < 3) &
                   (center[:, 1] > 2) & (center[:, 1] < 18))
        self.assertFalse(opening.any())

    def test_rejects_mixed_misplaced_and_other_map(self):
        group = parts()
        self.assertFalse(matches('miramar', group))
        self.assertFalse(matches('erangel', group + [dict(name='unknown')]))
        moved = copy.deepcopy(group)
        moved[0]['transform'][4] += 10
        self.assertFalse(matches('erangel', moved))
        rotated = copy.deepcopy(group)
        rotated[0]['transform'][:4] = [0, 1, -1, 0]
        self.assertFalse(matches('erangel', rotated))
        boatyard = copy.deepcopy(group)
        for part in boatyard:
            part['transform'][4] -= 4227
            part['transform'][5] -= 3159
        self.assertFalse(matches('erangel', boatyard))


if __name__ == '__main__':
    unittest.main()

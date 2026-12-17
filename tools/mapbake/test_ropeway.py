import unittest

import numpy as np

import ropeway


class Field:
    def __init__(self, height=109.4, ground=85.):
        self.height = height
        self.ground = ground

    def sample(self, east, south, *, raw=False):
        return self.height if raw else self.ground


def support():
    return {'name': 'SM_VK_CableCar_Support_07',
            'transform': [-1., 0., 0., -1., 2679.21, 1428.50],
            'origin_height_m': 87.70,
            'vertical_bounds_m': [82., 109.35],
            'local_bounds_m': [-22., -14.09, -5.7, 22., 13.97, 21.65]}


class RopewayTests(unittest.TestCase):
    def test_missing_high_platform_is_restored_without_enclosing_interior(self):
        result = ropeway.restore(support(), {}, Field())
        self.assertEqual({'deck_0', 'wall_0'}, set(result))
        faces = result['deck_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertEqual((12, 3, 3), faces.shape)
        self.assertAlmostEqual(109.35, float(faces[:, :, 1].max()), places=4)
        self.assertGreater(float(faces[:, :, 1].min()), 109.)
        area = np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0],
                                       faces[:, 2] - faces[:, 0]), axis=1)
        self.assertTrue((area > 0).all())

    def test_four_grounded_posts_leave_the_center_open(self):
        result = ropeway.restore(support(), {}, Field())
        walls = result['wall_0']
        self.assertEqual((48, 3, 3), walls.shape)
        self.assertAlmostEqual(84.9, float(walls[:, :, 1].min()), places=4)
        self.assertAlmostEqual(109.17, float(walls[:, :, 1].max()), places=4)
        self.assertEqual(float(result['deck_0'][:, :, 1].min()),
                         float(walls[:, :, 1].max()))
        local = (walls - [2679.21, 87.7, 1428.5]) @ np.diag([-1., 1., -1.])
        self.assertTrue((np.abs(local[:, :, 2]) > 11.5).all())
        for index, (x, z) in enumerate(((-11.8, -11.79), (-11.8, 11.81),
                                        (10.34, -11.79), (10.34, 11.81))):
            points = local[index*12:(index+1)*12]
            self.assertAlmostEqual(x, float(points[:, :, 0].mean()), places=2)
            self.assertAlmostEqual(z, float(points[:, :, 2].mean()), places=2)
            self.assertTrue((np.linalg.norm(np.cross(points[:, 1]-points[:, 0],
                                                      points[:, 2]-points[:, 0]), axis=1) > 0).all())

    def test_skips_secret_room_and_unreviewed_placements(self):
        p = support()
        p.update(name='SM_VK_Cable_Station_03',
                 transform=[-.7071, .7071, -.7071, -.7071, 2766.54, 1577.34],
                 origin_height_m=42.02)
        self.assertIsNone(ropeway.restore(p, {}, Field()))
        p = support(); p['transform'] = [1, 0, 0, 1, 2679.21, 1428.5]
        self.assertIsNone(ropeway.restore(p, {}, Field()))
        p = support(); p['transform'][1] = .01
        self.assertIsNone(ropeway.restore(p, {}, Field()))
        p = support(); p['origin_height_m'] += 1
        self.assertIsNone(ropeway.restore(p, {}, Field()))
        p = support(); p['transform'][0] = np.nan
        self.assertIsNone(ropeway.restore(p, {}, Field()))
        p = support(); p['vertical_bounds_m'] = []
        self.assertIsNone(ropeway.restore(p, {}, Field()))

    def test_every_surveyed_placement(self):
        for site in ropeway.SITES:
            with self.subTest(site=site):
                p = support()
                p['transform'] = list(site[:6])
                p['origin_height_m'] = site[6]
                p['vertical_bounds_m'] = [site[6] - 5.7, site[6] + 21.65]
                self.assertIsNotNone(ropeway.restore(p, {}, Field(site[6] + 21.65,
                                                                 site[6] - 2)))

    def test_rejects_conflicts_and_unverified_surface(self):
        self.assertIsNone(ropeway.restore(support(), {}, Field(100.)))
        face = np.array([[[2678., 109.35, 1427.], [2680., 109.35, 1427.],
                          [2679., 109.35, 1429.]]], dtype='<f4')
        self.assertIsNone(ropeway.restore(support(), {'roof_0': face}, Field()))
        face[:, :, 1] -= 5
        self.assertIsNotNone(ropeway.restore(support(), {'roof_0': face}, Field()))

    def test_ambiguous_ground_or_post_collision_skips_platform(self):
        self.assertIsNone(ropeway.restore(support(), {}, Field(109.4, 70.)))
        self.assertIsNone(ropeway.restore(support(), {}, Field(109.4, np.nan)))
        face = np.array([[[2690.6, 90., 1440.1], [2691.4, 90., 1440.1],
                          [2691., 95., 1440.4]]], dtype='<f4')
        self.assertIsNone(ropeway.restore(support(), {'wall_0': face}, Field()))


if __name__ == '__main__':
    unittest.main()

import unittest

import numpy as np

import work_spans as bridge
from forms import Mesh


def parts():
    frame = [.955, .2967, -.4153, 1.337, 3620.69, 3155.84]
    rows = [
        ('SM_Tiger_Bridge_Big_01_2', frame, 20.23,
         [-22.44, -13.3, -7.11, 1.09, 13.3, 1.39]),
        ('SM_Tiger_Bridge_Big_02', frame, 20.23,
         [.9, -13.3, -7.11, 141.36, 13.3, .35]),
        ('SM_Tiger_Bridge_Big_Construction_02',
         [.955, .2967, -.4153, 1.337, 3755.41, 3197.69], 20.23,
         [-.02, -12.31, -7.11, 3.7, 12.31, 1.39]),
        ('SM_Tiger_Forklift1', [.9848, -.1736, .1736, .9848, 3679.56, 3165.38],
         20.24, [-2.7, -.72, -.02, 1.8, .72, 2.64]),
    ]
    return [dict(name=n, transform=list(t), origin_height_m=h, local_bounds_m=b)
            for n, t, h, b in rows]


class Field:
    def sample(self, east, south, *, raw=False):
        return 18.0


def local(faces):
    frame = Mesh(parts()[1])
    return (faces - frame.origin) @ np.linalg.inv(frame.basis)


class WorkSpansTest(unittest.TestCase):
    def test_strict_family_and_exception(self):
        group = parts()
        self.assertTrue(bridge.matches('taego', group))
        self.assertFalse(bridge.matches('rondo', group))
        self.assertFalse(bridge.matches('taego', group[:-1]))
        group[0]['transform'][4] += .5
        self.assertFalse(bridge.matches('taego', group))
        group = parts()
        group[-1] = group[0]
        self.assertFalse(bridge.matches('taego', group))
        east = [dict(name='SM_Tiger_Bridge_Big_01_2',
                     transform=[-.955, -.2967, .4153, -1.337, 3890.62, 3239.68]),
                dict(name='SM_Tiger_Bridge_Big_Construction_01',
                     transform=[-.955, -.2967, .4153, -1.337, 3890.62, 3239.68]),
                dict(name='SM_Tiger_Crane_02', transform=[-.8, .6, -.6, -.8, 3875.97, 3221.32])]
        self.assertFalse(bridge.matches('taego', east))

    def test_deck_seams_gap_support_and_forklift(self):
        result = bridge.build(parts(), {'wall_0': np.ones((1, 3, 3))}, Field())
        deck = local(result['deck_0'])
        vertices = deck.reshape(-1, 3)
        self.assertAlmostEqual(144.77, float(vertices[:, 0].max()), delta=.03)
        for x, y in [(-40, -2.18), (-22.44, 1.39), (1.09, 1.39),
                     (3.09, .35), (139.07, .35), (141.07, 1.39)]:
            near = abs(vertices[:, 0] - x) < .03
            self.assertTrue(near.any(), x)
            self.assertAlmostEqual(y, float(vertices[near, 1].max()), delta=.03)
        wall = local(result['wall_0']).reshape(-1, 3)
        for x in (54.27, 92.65, 138.86):
            near = (abs(wall[:, 0] - x) < 1) & (abs(wall[:, 1] + 7.17) < .03)
            self.assertTrue(near.any(), x)
        forklift = Mesh(parts()[-1])
        v = (result['wall_0'] - forklift.origin) @ np.linalg.inv(forklift.basis)
        v = v.reshape(-1, 3)
        nearby = v[(abs(v[:, 0]) < 3) & (abs(v[:, 2]) < 1)]
        self.assertAlmostEqual(2.64, float(nearby[:, 1].max()), delta=.03)
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
            self.assertTrue(np.all(np.linalg.norm(cross, axis=1) > 1e-5))

    def test_guards(self):
        group = parts()
        group[0]['origin_height_m'] += 1
        self.assertIsNone(bridge.build(group, {'wall_0': np.ones((1, 3, 3))}, Field()))
        self.assertIsNone(bridge.build(parts(), {}, Field()))
        class Unknown:
            def sample(self, east, south, *, raw=False):
                return float('nan')
        self.assertIsNone(bridge.build(parts(), {'wall_0': np.ones((1, 3, 3))}, Unknown()))

    def test_approach_follows_surveyed_ground_across_width(self):
        class SurveyField:
            def sample(self, east, south, *, raw=False):
                return 17.67 if south < 3135 else 19.10 if south < 3150 else 15.45

        result = bridge.build(parts(), {'wall_0': np.ones((1, 3, 3))}, SurveyField())
        vertices = local(result['deck_0']).reshape(-1, 3)
        for z, height in [(-13.3, 17.72), (0, 19.15), (13.3, 15.50)]:
            select = (abs(vertices[:, 0] + 40) < .03) & (abs(vertices[:, 2] - z) < .03)
            self.assertTrue(select.any(), z)
            self.assertAlmostEqual(height, float(vertices[select, 1].max()) + 20.23, delta=.03)


if __name__ == '__main__':
    unittest.main()

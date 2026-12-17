import unittest
from types import SimpleNamespace
import numpy as np
import shack_panels as shack
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union


def snapshot():
    models = {'base': {'name': shack.BASE, 'bbox': [-2.28, -2.83, -3, 1.58, 4.93, .5]},
              '01': {'name': shack.SHEET + '01', 'bbox': [-1.12, -.94, -.07, 1.11, .94, .11]},
              '03': {'name': shack.SHEET + '03', 'bbox': [-1.32, -.81, -.07, 1.33, .81, .05]}}
    rows = [('1_1/b/0', ['base', 1, 0, 0, 1, 100, 200, 10, 0, []])]
    for i, (name, x, z, h, sign) in enumerate(shack.SLOTS):
        rows.append((f'1_1/b/{i+1}', [name, sign*.9, 0, 0, sign, 100+x, 200+z, 10+h, 0, []]))
    return SimpleNamespace(slug='sanhok', models=models, jobs={'1_1': {'instances': rows}})


class ShackTests(unittest.TestCase):
    def test_adds_nine_individual_roof_sheets_and_supports(self):
        snap = snapshot()
        [(owner, parts)] = list(shack.collect(snap))
        self.assertEqual('1_1', owner)
        result = shack.restore(parts, {}, None)
        self.assertEqual({'roof_0', 'wall_0'}, set(result))
        self.assertEqual(108, len(result['roof_0']))
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 0))

    def test_ambiguous_and_collision_rejected(self):
        snap = snapshot()
        snap.jobs['1_1']['instances'].append(('1_1/b/other', list(snap.jobs['1_1']['instances'][1][1])))
        self.assertEqual([], list(shack.collect(snap)))
        snap = snapshot(); _, parts = next(shack.collect(snap))
        collision = np.array([[[98, 14, 196], [103, 14, 196], [100, 14, 206]]])
        self.assertIsNone(shack.restore(parts, {'roof_0': collision}, None))
        snap.slug = 'erangel'
        self.assertEqual([], list(shack.collect(snap)))

    def test_nearby_unrelated_sheet_and_missing_sheet(self):
        snap = snapshot()
        other = list(snap.jobs['1_1']['instances'][1][1])
        other[5] += 7
        snap.jobs['1_1']['instances'].append(('1_1/b/other', other))
        _, parts = next(shack.collect(snap))
        self.assertNotIn('1_1/b/other', [p['key'] for p in parts])
        snap.jobs['1_1']['instances'].pop(1)
        self.assertEqual([], list(shack.collect(snap)))

    def test_roof_slopes_share_planes_and_posts_reach_roof(self):
        _, parts = next(shack.collect(snapshot()))
        result = shack.restore(parts, {}, None)
        roof = result['roof_0'].reshape(9, 12, 3, 3)
        for group, slope in (([0, 1, 4, 5, 6], .505), ([2, 3, 7, 8], -.463)):
            planes = []
            for i in group:
                vertices = roof[i].reshape(-1, 3)
                self.assertGreater(np.ptp(vertices[:, 1]), .7)
                planes.extend(vertices[:, 1] - slope * vertices[:, 0])
            self.assertLess(np.ptp(planes), .17)
        roof_plan = unary_union([Polygon(face[:, ::2]) for face in result['roof_0']])
        self.assertFalse(roof_plan.covers(Point(100, 200)))
        posts = result['wall_0'].reshape(4, 12, 3, 3)
        for post in posts:
            points = post.reshape(-1, 3)
            x, z = points[:, 0].mean(), points[:, 2].mean()
            covering = [face for face in result['roof_0']
                        if Polygon(face[:, ::2]).area > .001 and
                        Polygon(face[:, ::2]).buffer(.001).covers(Point(x, z))]
            self.assertTrue(covering)
            heights = []
            for face in covering:
                normal = np.cross(face[1] - face[0], face[2] - face[0])
                heights.append(face[0, 1] - (normal[0] * (x-face[0, 0]) +
                                              normal[2] * (z-face[0, 2])) / normal[1])
            bottom = min(heights)
            self.assertLess(abs(points[:, 1].max() - bottom), .12)


if __name__ == '__main__':
    unittest.main()

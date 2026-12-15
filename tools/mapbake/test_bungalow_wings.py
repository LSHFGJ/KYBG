import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import bungalow_wings as b
from roof_frames import _sides, layout


def parts(origin=(0., 0.), *, angle=0., base=10., pattern=0):
    u = np.array([np.cos(angle), np.sin(angle)])
    v = np.array([-u[1], u[0]])
    result = []
    def add(name, point):
        x, z, h = point
        pos = np.asarray(origin) + x*u + z*v
        a, c = (v, -u) if name == b.PILLAR else (u, v)
        result.append({'name': name, 'transform': [*a, *c, *pos], 'origin_height_m': base+h})
    for x, h in zip(b.ROW_OFFSETS, b.ROW_HEIGHTS):
        for z in np.linspace(-11, 11, 8):
            add(b.M03, (x-2.97, z, h))
    for i, x in enumerate(np.linspace(-2.95, 2.74, 11)):
        add(b.M04, (x, (-1)**i*10.4, .68*(x+2.97)+.15))
    if pattern == 0:
        pillar_x = [-3.01, -2.31, -1.61, 0., 1.53]
        pillar_z = [-13.37, -4.49, 4.39]
        wall = [(-2.23,-1.58,.16),(-2.23,10.39,.16),(-1.68,4.81,-1.18),
                (-1.68,4.81,-.17),(3.62,4.81,-1.18),(3.62,4.81,-.17)]
    else:
        pillar_x = [-2.96, -2.31, -.8, .79, 1.51]
        pillar_z = [-7.1, 1.78, 10.66]
        wall = [(-2.24,-7.59,-.17),(-2.24,-7.59,.15),(-2.21,-1.5,-.14),
                (-2.2,-1.64,.17),(-2.2,10.34,.16),(-2.18,10.34,-.17)]
    for x in pillar_x:
        for z in pillar_z:
            add(b.PILLAR, (x, z, .68*(x+2.97)+.12))
    for point in wall:
        add(b.WALL, point)
    return result


def snapshot(west, east):
    rows = [(i, [p['name'], p]) for i, p in enumerate(west + east)]
    models = {p['name']: {'name': p['name']} for p in west + east}
    families = [list(range(len(west))), list(range(len(west), len(rows)))]
    return SimpleNamespace(slug='sanhok', models=models,
                           jobs={'5_13': {'instances': rows, 'families': families}})


class WingTests(unittest.TestCase):
    def test_sheet_overhang_extends_the_slope_but_not_the_pillar_line(self):
        angle = .6
        u = np.array([np.cos(angle), np.sin(angle)])
        west = parts((200, 300), angle=angle)[:-6]
        for module in west[:40]:
            pivot = np.asarray(module["transform"][4:])
            module["outlines"] = [[pivot - .87 * u, pivot + .87 * u]]
        roof = b.build(west, {}, None)["roof_0"]
        uv = (roof[:, :, ::2] - [200, 300]) @ u
        self.assertAlmostEqual(-3.84, uv.min(), delta=.001)
        self.assertAlmostEqual(3.6292, uv.max(), delta=.001)
        self.assertAlmostEqual(14.21, float(roof[:, :, 1].max()), delta=.001)
        self.assertAlmostEqual(9.385, float(roof[:, :, 1].min()), delta=.01)
        frame = layout(west, roof, "bungalow_wing")
        side, = _sides(frame, "bungalow_wing")
        self.assertAlmostEqual(-2.19, (frame.center - [200, 300]) @ u + side, delta=.01)
        self.assertAlmostEqual(9.94, frame.low, delta=.001)

    def test_rotated_pair_preserves_walls_and_has_thickness(self):
        u = np.array([np.cos(.4), np.sin(.4)])
        v = np.array([-u[1], u[0]])
        west = parts((200, 300), angle=.4, pattern=0)
        east = parts(np.array([200,300])+7.24*u-2.72*v, angle=.4+np.pi, pattern=1)
        with patch.object(b, 'instance_record', side_effect=lambda row, model, key: row[1]):
            self.assertEqual(2, len(list(b.collect(snapshot(west, east)))))
        old = {'roof_0': np.zeros((1,3,3), dtype='<f4'), 'wall_0': np.ones((1,3,3), dtype='<f4')}
        roofs = [b.build(p, old, None) for p in (west, east)]
        self.assertTrue(all(r is not None for r in roofs))
        for r in roofs:
            self.assertTrue(np.array_equal(old['wall_0'], r['wall_0']))
            tri = r['roof_0']
            self.assertEqual(np.dtype('<f4'), tri.dtype)
            self.assertGreaterEqual(len(tri), 12)
            self.assertTrue(np.all(np.linalg.norm(np.cross(tri[:,1]-tri[:,0], tri[:,2]-tri[:,0]), axis=1)>0))
            self.assertAlmostEqual(14.21, float(tri[:,:,1].max()), delta=.03)
        ridges = [r['roof_0'].reshape(-1,3) for r in roofs]
        ridges = [x[x[:,1]>14.20][:, (0,2)] for x in ridges]
        self.assertTrue(all(min(np.linalg.norm(ridges[0]-p,axis=1))<.12 for p in ridges[1][:2]))

    def test_reject_mixed_and_matrix_distortion(self):
        p = parts(pattern=0)
        self.assertTrue(b.matches('sanhok', p))
        self.assertFalse(b.matches('rondo', p))
        self.assertFalse(b.matches('sanhok', p[:-1]))
        p[0]['transform'][4] += .5
        self.assertFalse(b.matches('sanhok', p))
        p = parts(pattern=0)
        p[1]['transform'][5] = p[0]['transform'][5]
        self.assertFalse(b.matches('sanhok', p))

    def test_roofs_without_wall_pillars_and_mixed_pair(self):
        west = parts(pattern=0)[:-6]
        east = parts((7.24, -2.72), angle=np.pi, pattern=1)[:-6]
        self.assertTrue(b.matches('sanhok', west))
        self.assertTrue(b.matches('sanhok', east))
        with patch.object(b, 'instance_record', side_effect=lambda row, model, key: row[1]):
            self.assertEqual(2, len(list(b.collect(snapshot(west, east)))))
            east_with_walls = parts((7.24, -2.72), angle=np.pi, pattern=1)
            self.assertEqual(2, len(list(b.collect(snapshot(west, east_with_walls)))))
            east.append({'name': 'unrelated', 'transform': [1,0,0,1,0,0]})
            self.assertEqual([], list(b.collect(snapshot(west, east))))
        roof = b.build(west, {}, None)
        self.assertIsNotNone(roof)
        self.assertGreater(len(roof['roof_0']), 0)
        self.assertFalse(b.matches('sanhok', east))

    def test_reject_missing_neighbor_wrong_height_and_fold(self):
        west = parts(pattern=0)
        east = parts((7.24, -2.72), angle=np.pi, base=20, pattern=1)
        with patch.object(b, 'instance_record', side_effect=lambda row, model, key: row[1]):
            self.assertEqual([], list(b.collect(snapshot(west, east))))
            self.assertEqual([], list(b.collect(snapshot(west, []))))
        east[0]['origin_height_m'] += 3
        self.assertIsNone(b.build(east, {'roof_0': np.zeros((1,3,3))}, None))
        displaced = parts(pattern=0)
        displaced[-1]['transform'][4] += 2
        self.assertFalse(b.matches('sanhok', displaced))
        west[-1]['origin_height_m'] += 3
        self.assertIsNone(b.build(west, {'roof_0': np.zeros((1,3,3))}, None))


if __name__ == '__main__':
    unittest.main()

import unittest
import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from lighthouse_quay import build, matches, COUNTS, ROAD, TOWER


def fixture():
    parts = []
    for name, count in COUNTS.items():
        for i in range(count):
            transform = [1, 0, 0, 1, 0, 0]
            outlines = []
            if name == ROAD:
                z = 5798.72 + 15.1*i
                transform = [0, -1, 1, 0, 2644.93, z]
                outlines = [[(2638.63,z), (2651.23,z), (2651.23,z+15.12), (2638.63,z+15.12)]]
            if name == TOWER:
                transform = [0, 1, -1, 0, 2645.37, 5990.78]
                outlines = [[(2641.62,5984.33), (2649.09,5984.33), (2649.09,5994.46), (2641.62,5994.46)]]
            if name == 'Baltic_Box_brush08_SM':
                z = 5753.86 + 100*i
                transform = [1, 0, 0, 1, 2644.93, z]
                outlines = [[(2638.74,z-50), (2651.12,z-50), (2651.12,z+50), (2638.74,z+50)]]
            part = dict(name=name, transform=transform, outlines=outlines,
                        vertical_bounds_m=[.76,4.72], origin_height_m=3.69)
            if name == 'Baltic_Box_brush08_SM':
                part['vertical_bounds_m'] = [-16.29, 3.71]
            if name == TOWER:
                part['roof_facets'] = [{'outlines': [[(2642.7,5988.1), (2648.0,5988.1),
                                                     (2648.0,5992.4), (2642.7,5992.4)]]}]
            parts.append(part)
    return parts


class LighthouseTest(unittest.TestCase):
    def test_removes_high_causeway_and_preserves_tower(self):
        parts = fixture()
        roof = np.array([[[2600,20.64,5800],[2700,20.64,5800],[2645,20.64,6100]],
                         [[2644,20.64,5990],[2645,20.64,5990],[2644,20.64,5991]]], dtype='<f4')
        wall = np.ones((1,3,3), dtype='<f4')
        result = build(parts, {'roof_7': roof, 'wall_0': wall}, None)
        self.assertGreater(len(result['roof_7']), 1)
        self.assertGreater(result['roof_7'][:,:,1].max(), 20.6)
        self.assertLess(result['roof_7'][:,:,0].max(), 2648.1)
        roof_tops = [Polygon(t[:, [0, 2]]) for t in result['roof_7'] if np.allclose(t[:, 1], 20.64, atol=.001, rtol=0)]
        self.assertAlmostEqual(22.79, unary_union(roof_tops).area, delta=.02)
        join = result['deck_0']
        join_tops = [Polygon(t[:, [0, 2]]) for t in join if np.allclose(t[:, 1], 3.71, atol=.001, rtol=0)]
        self.assertTrue(unary_union(join_tops).covers(Point(2644.93, 5982)))
        riser = join[np.all(np.abs(join[:, :, 2]-5979.94) < .002, axis=1)]
        riser = riser[np.ptp(riser[:, :, 1], axis=1) > .8]
        self.assertAlmostEqual(3.71, float(riser[:, :, 1].min()), places=2)
        self.assertAlmostEqual(4.60, float(riser[:, :, 1].max()), places=2)
        self.assertGreater(float(np.ptp(riser[:, :, 0])), 12.)
        np.testing.assert_array_equal(wall, result['wall_0'])
        self.assertAlmostEqual(4.72, float(result['deck_0'][:,:,1].max()), places=2)
        faces = result['deck_0']
        tops = [Polygon(t[:, [0, 2]]) for t in faces if np.allclose(t[:, 1], 4.72, atol=.001, rtol=0)]
        road = unary_union(tops)
        self.assertAlmostEqual(sum(p.area for p in tops), road.area, places=3)
        self.assertTrue(all(road.covers(Point(x, z)) for x in (2638.7, 2644.93, 2651.1)
                            for z in np.linspace(5798.73, 5979.93, 100)))
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:,1]-faces[:,0], faces[:,2]-faces[:,0]), axis=1) > 0))

    def test_clips_suspended_wall_but_keeps_tower(self):
        parts = fixture()
        roof = np.array([[[2600,20.64,5800],[2700,20.64,5800],[2645,20.64,6100]]], dtype='<f4')
        wall = np.array([[[2640,2.94,5850],[2640,5.65,5850],[2640,5.65,5860]],
                         [[2644,2.94,5990],[2644,5.65,5990],[2644,5.65,5991]]], dtype='<f4')
        result = build(parts, {'roof_7': roof, 'wall_3': wall}, None)
        outside = result['wall_3'][result['wall_3'][:,:,2].mean(axis=1) < 5900]
        self.assertLessEqual(outside[:,:,1].max(), 4.7201)
        self.assertGreater(result['wall_3'][:,:,1].max(), 5.6)

    def test_join_deduplicates_only_fully_supported_sides(self):
        roof = np.array([[[2600,20.64,5800],[2700,20.64,5800],[2645,20.64,6100]]], dtype='<f4')
        wall = np.array([[[2638.74,2.94,5979.94],[2638.74,4.72,5979.94],
                          [2638.74,4.72,6003.86]],
                         [[2638.74,2.94,5979.94],[2638.74,4.72,6003.86],
                          [2638.74,2.94,6003.86]]], dtype='<f4')
        result = build(fixture(), {'roof_7': roof, 'wall_3': wall}, None)
        deck = result['deck_0']
        for x, expected in ((2638.74, 0), (2651.12, 2)):
            sides = deck[np.all(np.abs(deck[:,:,0]-x) < .0001, axis=1)]
            sides = sides[(sides[:,:,2].min(axis=1) > 5979.93) &
                          (sides[:,:,2].max(axis=1) < 5984.34)]
            self.assertEqual(expected, len(sides))
        shifted = wall.copy()
        shifted[:,:,0] += .01
        result = build(fixture(), {'roof_7': roof, 'wall_3': shifted}, None)
        sides = result['deck_0'][np.all(np.abs(result['deck_0'][:,:,0]-2638.74) < .0001, axis=1)]
        self.assertEqual(2, len(sides))
        partial = wall.copy()
        partial[:,:,2] = np.minimum(partial[:,:,2], 5980.94)
        result = build(fixture(), {'roof_7': roof, 'wall_3': partial}, None)
        sides = result['deck_0'][np.all(np.abs(result['deck_0'][:,:,0]-2638.74) < .0001, axis=1)]
        self.assertEqual(2, len(sides))
        riser = deck[np.all(np.abs(deck[:,:,2]-5979.94) < .002, axis=1)]
        self.assertGreater(float(riser[:,:,1].max()), 4.59)

    def test_missing_roof_evidence_rejected(self):
        parts = fixture()
        next(p for p in parts if p['name'] == TOWER)['roof_facets'] = []
        roof = np.array([[[2600,20.64,5800],[2700,20.64,5800],[2645,20.64,6100]]], dtype='<f4')
        self.assertIsNone(build(parts, {'roof_7': roof}, None))

    def test_existing_deck_is_rejected(self):
        roof = np.array([[[2600,20.64,5800],[2700,20.64,5800],[2645,20.64,6100]]], dtype='<f4')
        self.assertIsNone(build(fixture(), {'roof_7': roof, 'deck_0': roof}, None))

    def test_rejects_other_map_and_modified_group(self):
        parts = fixture()
        self.assertFalse(matches('taego', parts))
        parts[-1]['transform'][4] += .03
        self.assertFalse(matches('erangel', parts))
        self.assertIsNone(build(parts, {'roof_7': np.empty((0,3,3))}, None))


if __name__ == '__main__':
    unittest.main()

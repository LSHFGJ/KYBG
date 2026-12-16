"""A common apron must not turn two tank rows into a covered hall."""
import unittest

import numpy as np
from shapely import Polygon, contains_xy, polygons, union_all

from survey import heights
from test_industrial_halls import ROOT, sample
import tank_yards as tanks


@unittest.skipUnless((ROOT / 'prepass.json').is_file(), 'requires the offline Erangel data')
class TankYardsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        group, cls.old, cls.field = sample('18_24', 111)
        cls.parts = group['parts']

    def test_independent_tops_and_original_apron(self):
        from rules import special
        self.assertEqual('tank_yard', special('erangel', self.parts))
        self.assertTrue(tanks.matches('erangel', self.parts))
        new = tanks.build(self.parts, self.old, self.field)
        self.assertIsNotNone(new)
        np.testing.assert_array_equal(new['slab_0'], self.old['slab_0'])
        anchors = np.asarray([p['transform'][4:] for p in self.parts if p['name'] != tanks.BASE])
        levels = heights(new['roof_1'], anchors)
        np.testing.assert_allclose(levels, self.field.sample(*anchors.T, raw=True), atol=.1)
        np.testing.assert_allclose(levels, [16.92]*4 + [8.25]*4, atol=.02)
        open_yard = np.asarray([[4651., 6292.], [4681., 6308.], [4648., 6319.]])
        self.assertTrue((heights(self.old['roof_2'], open_yard) > 16.).all())
        self.assertTrue((heights(np.concatenate(list(new.values())), open_yard) < 2.2).all())
        top = new['roof_1']
        flat = top[np.ptp(top[:, :, 1], axis=1) < .001]
        self.assertEqual(len(union_all(polygons(flat[:, :, ::2])).geoms), 8)

    def test_walls_reach_both_ends_and_do_not_penetrate_low_tops(self):
        new = tanks.build(self.parts, self.old, self.field)
        for faces in new.values():
            a, b, c = faces.transpose(1, 0, 2)
            self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0.))
        walls = np.concatenate((new['wall_0'], new['wall_1'])).reshape(-1, 3)
        for p in self.parts:
            if p['name'] == tanks.BASE:
                continue
            outline = Polygon(p['outlines'][0]).buffer(.04)
            near = contains_xy(outline, walls[:, 0], walls[:, 2])
            self.assertGreater(int(near.sum()), 50)
            self.assertLessEqual(walls[near, 1].min(), .20)
            self.assertAlmostEqual(walls[near, 1].max(), p['vertical_bounds_m'][1], delta=.02)

    def test_other_clusters_and_changed_caps_are_not_rebuilt(self):
        self.assertFalse(tanks.matches('erangel', self.parts[:-1]))
        self.assertFalse(tanks.matches('miramar', self.parts))
        changed = dict(self.old, roof_2=self.old['roof_2'] + [0., 2., 0.])
        self.assertIsNone(tanks.build(self.parts, changed, self.field))
        self.assertIsNone(tanks.build(self.parts, self.old, None))
        self.assertIsNone(tanks.build(self.parts, dict(self.old, stairs=self.old['wall_0']), self.field))

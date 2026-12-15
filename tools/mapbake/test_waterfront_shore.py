import unittest
from unittest.mock import patch
from copy import deepcopy

import numpy as np

import waterfront_shore as shore
from forms import prism
from shapely.geometry import box
from survey import heights


def part(name, x=0):
    return {'name': name, 'transform': [1., 0., 0., 1., float(x), 0.],
            'origin_height_m': 2., 'vertical_bounds_m': [-4., 2.],
            'local_bounds_m': [0., 0., -6., 2., 1., 0.],
            'outlines': [[(x, 0), (x+2, 0), (x+2, 1), (x, 1), (x, 0)]]}


class ShoreTest(unittest.TestCase):
    def test_existing_junction_replaces_only_the_river_wall_cap(self):
        wall = part(shore.RIVER)
        wall['vertical_bounds_m'] = [-17.95, -.26]
        retained = prism(box(-2., -1., 1., 3.), bottom=-.58, top=-.2)
        deck = shore._river([wall], existing=retained)['deck_0']
        inside, outside = heights(deck, np.array([[.5, .5], [1.5, .5]]))
        self.assertAlmostEqual(inside, -17.95, places=3)
        self.assertAlmostEqual(outside, -.26, places=3)
        self.assertAlmostEqual(float(deck[:, :, 1].min()), -17.95, places=3)

    def test_platforms_use_individual_footprints_and_heights(self):
        parts = [part(shore.RIVER), part(shore.RIVER, 5)]
        parts[1]['vertical_bounds_m'] = [-8., -1.]
        result = shore._river(parts)['deck_0']
        self.assertAlmostEqual(2., result[result[:, :, 0].mean(axis=1) < 3, :, 1].max())
        self.assertAlmostEqual(-1., result[result[:, :, 0].mean(axis=1) > 3, :, 1].max())
        self.assertLessEqual(np.ptp(result[:, :, 0], axis=1).max(), 2.01)

    def test_matching_rejects_changed_or_mixed_parts(self):
        group = deepcopy(SURVEY)
        self.assertTrue(shore.matches(group))
        for item in group:
            item['transform'][4] += .015
            item['transform'][0] += .0001
            item['vertical_bounds_m'][1] += .005
        self.assertTrue(shore.matches(group))
        self.assertFalse(shore.matches(group + [part('other')]))
        self.assertFalse(shore.matches(group[:-1]))
        changed = deepcopy(group)
        changed[0]['transform'][4] += 20
        self.assertFalse(shore.matches(changed))
        changed = deepcopy(group)
        changed[0]['transform'][0] *= -1
        self.assertFalse(shore.matches(changed))
        changed = deepcopy(group)
        changed[2]['vertical_bounds_m'][1] += 1
        self.assertFalse(shore.matches(changed))
        changed = deepcopy(group)
        stall = next(p for p in changed if p['name'] == 'SM_NE_Stall' and
                     p['vertical_bounds_m'][0] > 0)
        stall['vertical_bounds_m'] = [-.25, 2.35]
        self.assertFalse(shore.matches(changed))

    def test_each_other_part_is_independent_and_missing_geometry_fails(self):
        group = [part(shore.RIVER), part('other', 3), part('other', 6)]
        face = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], dtype='<f4')
        with patch.object(shore, 'matches', return_value=True), \
             patch.object(shore, '_engine', return_value={'wall_0': face}) as engine:
            result = shore.build(group, object())
            self.assertIsNotNone(result)
            self.assertEqual([['other'], ['other']],
                             [[p['name'] for p in call.args[0]] for call in engine.call_args_list])
        with patch.object(shore, 'matches', return_value=True), \
             patch.object(shore, '_engine', return_value={}):
            self.assertIsNone(shore.build(group, object()))

    def test_stall_keeps_open_middle(self):
        fixture = part('SM_NE_Stall')
        faces = shore._stall(fixture)
        self.assertEqual({'wall_0', 'roof_0'}, set(faces))
        walls = faces['wall_0']
        self.assertFalse(np.any((walls[:, :, 0].min(axis=1) < 1) &
                                (walls[:, :, 0].max(axis=1) > 1)))
        self.assertLess(walls[:, :, 1].min(), fixture['origin_height_m'] - 6)

    def test_river_has_source_depth_and_no_intervening_fill(self):
        banks = [part(shore.RIVER), part(shore.RIVER, 5)]
        banks[1]['vertical_bounds_m'] = [-8., -1.]
        faces = shore._river(banks)['deck_0']
        self.assertAlmostEqual(-4, faces[faces[:, :, 0].mean(axis=1) < 3, :, 1].min())
        self.assertAlmostEqual(-8, faces[faces[:, :, 0].mean(axis=1) > 3, :, 1].min())
        self.assertFalse(any(np.min(face[:, 0]) < 3 and np.max(face[:, 0]) > 4
                             for face in faces))

    def test_floor_and_roof_stay_at_their_surveyed_tops(self):
        fixture = part('SM_NE_Concrete_Floor_04')
        result = shore._platform([fixture], 'deck_0')['deck_0']
        self.assertAlmostEqual(2, result[:, :, 1].max())
        self.assertAlmostEqual(1.8, result[:, :, 1].min(), places=5)

    def test_engine_attachment_discards_slabs_and_limits_height(self):
        fixture = part('bridge accessory')
        face = np.array([[[0, -10, 0], [1, 1, 0], [0, 1, 1]]], dtype='<f4')
        with patch.object(shore, '_engine', return_value={'wall_0': face.copy(),
                                                          'slab_2': face.copy()}):
            result = shore._attachment(fixture, object())
        self.assertEqual({'wall_0'}, set(result))
        self.assertEqual(-4., result['wall_0'][:, :, 1].min())

# Representative placements recorded from the Rondo 27_23 family.
SURVEY = [
    {'name': 'SM_NE_DownTown_FootBridge_03', 'transform': [-0.985, -0.174, 0.174, -0.985, 6833.35, 5876.14], 'vertical_bounds_m': [7.15, 10.85]},
    {'name': 'SM_NE_DownTown_FootBridge_04', 'transform': [-0.985, -0.174, 0.174, -0.985, 6844.4, 5878.04], 'vertical_bounds_m': [2.09, 8.64]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6828.0, 5882.7], 'vertical_bounds_m': [-15.1, 2.59]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6843.21, 5885.3], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_Stall', 'transform': [0.985, 0.174, -0.174, 0.985, 6895.05, 5887.25], 'vertical_bounds_m': [2.6, 5.2]},
    {'name': 'SM_NE_Architec_Roof', 'transform': [1.28, 0.226, -0.295, 1.674, 6861.95, 5909.01], 'vertical_bounds_m': [-1.87, 3.06]},
    {'name': 'SM_NE_Concrete_Floor_02', 'transform': [1.083, 0.191, -0.191, 1.083, 6862.01, 5908.65], 'vertical_bounds_m': [-2.73, -0.09]},
    {'name': 'SM_NE_Concrete_Floor_02', 'transform': [0.788, 0.139, -0.139, 0.788, 6870.29, 5905.93], 'vertical_bounds_m': [-2.81, -0.17]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6902.29, 5895.75], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6872.75, 5890.53], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_Escalator_01', 'transform': [0.174, -0.985, 0.985, 0.174, 7004.78, 5878.39], 'vertical_bounds_m': [-2.51, 4.04]},
    {'name': 'SM_NE_DownTown_FootBridge_03', 'transform': [-0.985, -0.174, 0.174, -0.985, 7030.44, 5910.88], 'vertical_bounds_m': [7.15, 10.85]},
    {'name': 'SM_NE_DownTown_FootBridge_04', 'transform': [-0.985, -0.174, 0.174, -0.985, 7041.45, 5912.79], 'vertical_bounds_m': [2.09, 8.64]},
    {'name': 'SM_NE_Concrete_Floor_04', 'transform': [-0.197, 1.184, -1.184, -0.197, 6997.92, 5924.53], 'vertical_bounds_m': [-5.78, -3.16]},
    {'name': 'SM_NE_Concrete_Floor_04', 'transform': [-0.18, 1.085, -1.085, -0.18, 6993.42, 5951.85], 'vertical_bounds_m': [-5.86, -3.24]},
    {'name': 'SM_NE_Concrete_Floor_04', 'transform': [-0.197, 1.184, -1.184, -0.197, 7021.6, 5928.46], 'vertical_bounds_m': [-5.78, -3.16]},
    {'name': 'SM_NE_Concrete_Floor_04', 'transform': [-0.18, 1.085, -1.085, -0.18, 7017.25, 5955.8], 'vertical_bounds_m': [-5.86, -3.24]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6990.92, 5911.41], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7020.46, 5916.63], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6966.42, 5942.69], 'vertical_bounds_m': [-17.95, -0.26]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6995.97, 5947.91], 'vertical_bounds_m': [-17.95, -0.26]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7050.0, 5921.85], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7079.54, 5927.07], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7109.09, 5932.29], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7138.63, 5937.51], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7055.06, 5958.32], 'vertical_bounds_m': [-17.95, -0.26]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7025.51, 5953.13], 'vertical_bounds_m': [-17.95, -0.26]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7114.15, 5968.77], 'vertical_bounds_m': [-17.95, -0.26]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7143.69, 5973.98], 'vertical_bounds_m': [-17.95, -0.26]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7084.6, 5963.54], 'vertical_bounds_m': [-17.95, -0.26]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6931.83, 5900.97], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 6961.37, 5906.19], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_Stall', 'transform': [0.985, 0.174, -0.174, 0.985, 6919.03, 5891.48], 'vertical_bounds_m': [2.6, 5.2]},
    {'name': 'SM_NE_Stall', 'transform': [0.985, 0.174, -0.174, 0.985, 7075.17, 5919.01], 'vertical_bounds_m': [2.6, 5.2]},
    {'name': 'SM_NE_Stall', 'transform': [0.985, 0.174, -0.174, 0.985, 7130.59, 5964.21], 'vertical_bounds_m': [-0.25, 2.35]},
    {'name': 'SM_NE_Stall', 'transform': [0.985, 0.174, -0.174, 0.985, 6981.59, 5937.94], 'vertical_bounds_m': [-0.25, 2.35]},
    {'name': 'SM_NE_StreetStall_03', 'transform': [0.985, 0.174, -0.174, 0.985, 6983.69, 5908.92], 'vertical_bounds_m': [2.5, 4.83]},
    {'name': 'SM_NE_StreetStall_03', 'transform': [0.985, 0.174, -0.174, 0.985, 7056.17, 5921.76], 'vertical_bounds_m': [2.5, 4.83]},
    {'name': 'SM_NE_StreetStall_03', 'transform': [-0.985, -0.174, 0.174, -0.985, 7053.52, 5921.29], 'vertical_bounds_m': [2.5, 4.83]},
    {'name': 'SM_NE_StreetStall_03', 'transform': [0.985, 0.174, -0.174, 0.985, 7100.44, 5929.51], 'vertical_bounds_m': [2.5, 4.83]},
    {'name': 'SM_NE_StreetStall_03', 'transform': [0.985, 0.174, -0.174, 0.985, 6939.42, 5901.17], 'vertical_bounds_m': [2.5, 4.83]},
    {'name': 'SM_NE_StreetStall_03', 'transform': [0.985, 0.174, -0.174, 0.985, 7158.35, 5939.72], 'vertical_bounds_m': [2.5, 4.83]},
    {'name': 'SM_NE_Stadium_SquareStructure_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7215.52, 5981.69], 'vertical_bounds_m': [-1.2, 3.26]},
    {'name': 'SM_NE_Stadium_SquareStructure_02', 'transform': [0.985, 0.174, -0.174, 0.985, 7215.52, 5981.69], 'vertical_bounds_m': [-1.39, 1.51]},
    {'name': 'SM_NE_Stall', 'transform': [0.985, 0.174, -0.174, 0.985, 7206.05, 5942.09], 'vertical_bounds_m': [2.6, 5.2]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7210.13, 5950.09], 'vertical_bounds_m': [-15.1, 2.59]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7168.17, 5942.74], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7197.72, 5947.96], 'vertical_bounds_m': [-15.09, 2.6]},
    {'name': 'SM_NE_River_Wall_01', 'transform': [0.985, 0.174, -0.174, 0.985, 7173.24, 5979.2], 'vertical_bounds_m': [-17.95, -0.26]},
    {'name': 'SM_VS7_DP_Main_Square_Floor_03', 'transform': [-0.174, 0.985, -0.985, -0.174, 7215.52, 5981.69], 'vertical_bounds_m': [-0.8, 0.2]},
    {'name': 'SM_VS7_DP_Main_Square_Floor_03', 'transform': [-0.985, -0.174, 0.174, -0.985, 7215.52, 5981.69], 'vertical_bounds_m': [-0.8, 0.2]},
    {'name': 'SM_VS7_DP_Main_Square_Floor_03', 'transform': [0.174, -0.985, 0.985, 0.174, 7215.52, 5981.69], 'vertical_bounds_m': [-0.8, 0.2]},
    {'name': 'SM_VS7_DP_Main_Square_Floor_03', 'transform': [0.985, 0.174, -0.174, 0.985, 7215.52, 5981.69], 'vertical_bounds_m': [-0.8, 0.2]},
]

if __name__ == '__main__':
    unittest.main()

import unittest

import numpy as np
from shapely.geometry import Point, Polygon

import breakwater
from rules import special


def sample_parts():
    rows = [
        ('SM_DO_Lighthouse_01', [-.6428, .7661, -.7661, -.6428, 5232.6, 1091.66]),
        ('SM_Tiger_Roof_Metal_Sheet__02', [-.7661, .6428, -.6428, -.7661, 5179.74, 1332.77]),
        ('SM_Tiger_Shipyard_Tiger_Dock01', [-1., -0., 0., -.9956, 5150.51, 1331.25]),
        ('SM_Tiger_Town_01_B', [0., 1., -1., 0., 5182.33, 1333.79]),
    ]
    for x in [5152.51, 5164.51, 5176.51, 5188.51, 5200.51, 5212.51,
              5224.51, 5236.51, 5248.53, 5260.53, 5272.53, 5284.53,
              5296.53, 5308.53, 5320.53]:
        rows.append(('SM_Tiger_Shipyard_Tiger_Dock02', [-1., -0., 0., -1., x, 1329.27]))
    for suffix, points in {
        '01': [(5164.45, 1231.55), (5164.46, 1266.13), (5164.46, 1300.72),
               (5164.46, 1335.3), (5171.31, 1236.41), (5171.31, 1270.99),
               (5171.31, 1305.58), (5171.31, 1340.16)],
        '02': [(5164.46, 1196.96), (5171.31, 1201.83)],
        '03': [(5186.46, 1133.96), (5193.31, 1138.82)],
    }.items():
        rows.extend(('SM_Tiger_Shipyard_Tiger_breakwater' + suffix,
                     [0., -1., 1., 0., x, z]) for x, z in points)
    rows.extend([('SM_Tiger_SteelPlates_01', [0., 1., -1., 0., 5161.9, 1337.78])] * 2)
    parts = [dict(name=name, transform=transform) for name, transform in rows]
    parts[0].update(vertical_bounds_m=[.47, 34.98], roof_facets=[dict(outlines=[
        [(5229.6, 1088.66), (5235.6, 1088.66), (5235.6, 1094.66),
         (5229.6, 1094.66), (5229.6, 1088.66)]])])
    parts[0]['outlines'] = [[(5228, 1087), (5237, 1087), (5237, 1099), (5228, 1099)]]
    for part in parts[1:]:
        part['vertical_bounds_m'] = [0, 7.4]
        part['outlines'] = []
    add_dock_geometry(parts)
    return parts


def covers(faces, x, z):
    point = Point(x, z)
    return any(Polygon(t[:, [0, 2]]).covers(point) for t in faces)


def add_dock_geometry(parts):
    for part in parts:
        if part['name'] not in (breakwater.PREFIX + 'Dock01', breakwater.PREFIX + 'Dock02'):
            continue
        a, b, c, d, east, south = part['transform']
        if part['name'].endswith('Dock01'):
            local = [(-2, 2), (-2, 8.3), (6.3, 8.3), (6.3, 0), (0, 0), (0, 2)]
            origin, high = 3.21, 3.31
        else:
            local = [(0, 0), (-12, 0), (-12, 6.3), (0, 6.3)]
            origin, high = 3.2, 3.3
        ring = [(east+a*x+c*z, south+b*x+d*z) for x, z in local]
        ring.append(ring[0])
        segments = [[*x, *y] for x, y in zip(ring, ring[1:])]
        part.update(outlines=[ring], origin_height_m=origin,
                    vertical_bounds_m=[origin-14.32, high],
                    sections=[dict(height_m=origin-14.32+3*i, segments=segments)
                              for i in range(5)])


class BreakwaterTest(unittest.TestCase):
    def test_offline_inspection_only_flags_the_reviewed_family(self):
        self.assertEqual("breakwater", special("taego", sample_parts()))
        self.assertIsNone(special("taego", sample_parts()[1:]))

    def test_giant_roof_is_limited_to_tower_and_other_layers_survive(self):
        roof = np.array([[[5144, 35, 1076], [5333, 35, 1076], [5333, 35, 1342]],
                         [[5144, 35, 1076], [5333, 35, 1342], [5144, 35, 1342]]], dtype='<f4')
        wall = np.array([[[1, 2, 3], [2, 2, 3], [1, 3, 3]]], dtype='<f4')
        self.assertTrue(covers(roof, 5326, 1326))
        result = breakwater.build(sample_parts(), {'roof_4': roof, 'wall_0': wall}, None)
        self.assertFalse(covers(result['roof_4'], 5326, 1326))
        self.assertTrue(covers(result['roof_4'], 5232.6, 1091.66))
        np.testing.assert_array_equal(wall, result['wall_0'][:len(wall)])

    def test_unreviewed_group_and_missing_evidence_are_rejected(self):
        parts = sample_parts()
        self.assertTrue(breakwater.matches('taego', parts))
        self.assertFalse(breakwater.matches('erangel', parts))
        self.assertFalse(breakwater.matches('taego', parts[:-1]))
        parts[1]['transform'][4] += 1
        self.assertFalse(breakwater.matches('taego', parts))
        self.assertIsNone(breakwater.build(sample_parts(), {}, None))

    def test_zero_sign_and_clipping_unrelated_high_walls(self):
        parts = sample_parts()
        for part in parts:
            part['transform'] = [0.0 if x == 0 else x for x in part['transform']]
        self.assertTrue(breakwater.matches('taego', parts))
        roof = np.array([[[5144, 35, 1076], [5333, 35, 1076], [5333, 35, 1342]],
                         [[5144, 35, 1076], [5333, 35, 1342], [5144, 35, 1342]]], dtype='<f4')
        walls = np.array([[[5180, 6, 1333], [5181, 20, 1333], [5180, 20, 1333]],
                          [[5232, 6, 1091], [5233, 20, 1091], [5232, 20, 1091]]], dtype='<f4')
        slab = np.array([[[1, 4, 2], [2, 4, 2], [1, 4, 3]]], dtype='<f4')
        result = breakwater.build(parts, {'roof_4': roof, 'wall_2': walls, 'slab_2': slab}, None)
        self.assertTrue(any(np.array_equal(t, walls[1]) for t in result['wall_2']))
        other = [t for t in result['wall_2'] if t[:, 0].max() < 5200]
        self.assertTrue(other)
        self.assertLessEqual(max(t[:, 1].max() for t in other), 7.401)
        np.testing.assert_array_equal(slab, result['slab_2'])
        parts[1]['vertical_bounds_m'][1] = 9
        self.assertIsNone(breakwater.build(parts, {'roof_4': roof, 'wall_2': walls}, None))

    def test_orientation_and_position_are_checked(self):
        parts = sample_parts()
        parts[5]['transform'][0] = 1
        self.assertFalse(breakwater.matches('taego', parts))
        parts = sample_parts()
        parts[5]['transform'][5] += .2
        self.assertFalse(breakwater.matches('taego', parts))

    def test_source_docks_form_a_deck_and_keep_open_water(self):
        parts = sample_parts()
        roof = np.array([[[5144, 35, 1076], [5333, 35, 1076], [5333, 35, 1342]],
                         [[5144, 35, 1076], [5333, 35, 1342], [5144, 35, 1342]]], dtype='<f4')
        result = breakwater.build(parts, {'roof_4': roof}, None)
        deck = result['deck_0']
        for x in [5158.51 + 12*i for i in range(8)] + [5254.53 + 12*i for i in range(7)]:
            self.assertTrue(covers(deck, x, 1326.12), x)
        self.assertTrue(covers(deck, 5147, 1326))
        self.assertTrue(covers(deck, 5248.52, 1326))
        self.assertFalse(covers(deck, 5255, 1320))
        self.assertFalse(covers(deck, 5182.33, 1333.79))
        self.assertAlmostEqual(3.31, float(deck[:, :, 1].max()), delta=.02)
        self.assertAlmostEqual(-11.12, float(result['wall_0'][:, :, 1].min()), delta=.02)

    def test_excess_wall_on_dock_is_clipped_without_touching_neighbour(self):
        parts = sample_parts()
        steel = next(p for p in parts if p['name'] == 'SM_Tiger_SteelPlates_01')
        steel['outlines'] = [[(5169, 1325), (5172, 1325), (5172, 1327), (5169, 1327)]]
        roof = np.array([[[5144, 35, 1076], [5333, 35, 1076], [5333, 35, 1342]],
                         [[5144, 35, 1076], [5333, 35, 1342], [5144, 35, 1342]]], dtype='<f4')
        wall = np.array([[[5252, 2, 1326], [5253, 3.57, 1326], [5252, 3.57, 1326]],
                         [[5252, 2, 1310], [5253, 3.57, 1310], [5252, 3.57, 1310]],
                         [[5170, 2, 1326], [5171, 3.57, 1326], [5170, 3.57, 1326]]], dtype='<f4')
        result = breakwater.build(parts, {'roof_4': roof, 'wall_1': wall}, None)
        dock = [t for t in result['wall_1'] if t[:, 0].mean() > 5200 and t[:, 2].mean() > 1320]
        self.assertLessEqual(max(t[:, 1].max() for t in dock), 3.311)
        self.assertTrue(any(np.array_equal(t, wall[1]) for t in result['wall_1']))
        self.assertTrue(any(np.array_equal(t, wall[2]) for t in result['wall_1']))

    def test_rejects_uncertain_source_or_existing_deck(self):
        parts = sample_parts()
        roof = np.array([[[5144, 35, 1076], [5333, 35, 1076], [5333, 35, 1342]],
                         [[5144, 35, 1076], [5333, 35, 1342], [5144, 35, 1342]]], dtype='<f4')
        self.assertIsNone(breakwater.build(parts, {'roof_4': roof, 'deck_0': roof}, None))
        next(p for p in parts if p['name'].endswith('Dock02'))['sections'] = []
        self.assertIsNone(breakwater.build(parts, {'roof_4': roof}, None))

    def test_roof_preconditions_and_optional_layers(self):
        parts = sample_parts()
        roof = np.array([[[5144, 35, 1076], [5333, 35, 1076], [5333, 35, 1342]],
                         [[5144, 35, 1076], [5333, 35, 1342], [5144, 35, 1342]]], dtype='<f4')
        extra = np.array([[[1, 2, 3], [2, 2, 3], [1, 3, 3]]], dtype='<f4')
        result = breakwater.build(parts, {'roof_4': roof, 'slab_3': extra}, None)
        self.assertNotIn('wall_1', result)
        self.assertNotIn('wall_2', result)
        np.testing.assert_array_equal(extra, result['slab_3'])
        self.assertIsNone(breakwater.build(parts, {'roof_4': roof[:0]}, None))
        roof[0, 0, 1] = np.nan
        self.assertIsNone(breakwater.build(parts, {'roof_4': roof}, None))


if __name__ == '__main__':
    unittest.main()

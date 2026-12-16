import unittest

import numpy as np

from forms import Mesh
import winter_attics


class WinterAtticsTest(unittest.TestCase):
    def setUp(self):
        self.house = {'name': 'SM_VK_HS_L_Residential_05',
                      'transform': [1, 0, 0, 1, 5125.57, 7411.39],
                      'origin_height_m': 21.96,
                      'sections': [{'height_m': 22.16}]}
        self.parts = [self.house,
                      {'name': 'SM_DO_Chimney_02', 'transform': [0, 1, -1, 0, 5121.01, 7407.35], 'origin_height_m': 26.11},
                      {'name': 'SM_DO_Chimney_02', 'transform': [0, 1, -1, 0, 5126.77, 7414.08], 'origin_height_m': 28.95},
                      {'name': 'SM_DO_BigWallElectricBox_01', 'transform': [-1, 0, 0, -1, 5126.17, 7400.23]}]
        self.parts += [{'name': 'DO_Roof_Trim03', 'transform': [1, 0, 0, 1, 5120, 7400]} for _ in range(34)]
        self.old = {}
        for name, height in [('slab_0', .24), ('slab_1', 4.15), ('slab_2', 6.99)]:
            mesh = Mesh(self.house)
            mesh.box((-6.56, height-.22, -11.33), (10.97, height, 7.46), role='slab')
            self.old[name] = mesh.faces('slab_0')
        self.old['wall_0'] = self.old['slab_0'].copy()
        self.old['wall_1'] = self.old['slab_1'].copy()
        self.old['wall_2'] = self.old['slab_2'].copy()
        self.group = {'doors': [{'height_m': 22.2}],
                      'details': [{'name': 'MH_Stair_a', 'vertical_bounds_m': [19.73, 22.56]}],
                      'fixtures': [{'name': 'ceilingfan', 'origin_height_m': 28.41}]}

    def test_remove_only_full_chimney_triggered_upper_plate(self):
        self.assertTrue(winter_attics.matches('vikendi', self.parts))
        result = winter_attics.build(self.parts, self.old, None, group=self.group)
        self.assertIsNotNone(result)
        self.assertNotIn('slab_2', result)
        for key in self.old.keys() - {'slab_2'}:
            np.testing.assert_array_equal(self.old[key], result[key])

    def test_preserve_unknown_groups_and_access(self):
        self.assertFalse(winter_attics.matches('erangel', self.parts))
        self.assertFalse(winter_attics.matches('vikendi', self.parts[1:]))
        mixed = self.parts + [{'name': 'SM_VK_Farm_WoodStorage', 'transform': [1, 0, 0, 1, 0, 0]}]
        self.assertFalse(winter_attics.matches('vikendi', mixed))
        self.assertIsNone(winter_attics.build(self.parts, self.old, None, group=None))
        for access in ({'doors': [{'height_m': 28.9}]},
                       {'details': [{'name': 'stair', 'vertical_bounds_m': [25, 29]}]},
                       {'fixtures': [{'name': 'DoorFrame', 'origin_height_m': 28.8}]}):
            self.assertIsNone(winter_attics.build(self.parts, self.old, None, group={**self.group, **access}))

    def test_preserve_lower_plate_with_access_at_chimney_height(self):
        group = {**self.group, 'doors': [{'height_m': 26.11}]}
        result = winter_attics.build(self.parts, self.old, None, group=group)
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(self.old['slab_1'], result['slab_1'])
        self.assertNotIn('slab_2', result)

    def test_reject_nonidentical_plate_and_extra_cut(self):
        changed = dict(self.old)
        changed['slab_2'] = self.old['slab_2'] + np.array([1, 0, 0], dtype='<f4')
        self.assertIsNone(winter_attics.build(self.parts, changed, None, group=self.group))
        self.house['sections'].append({'height_m': 28.73})
        self.assertIsNone(winter_attics.build(self.parts, self.old, None, group=self.group))

    def test_ground_fixture_does_not_hide_identical_upper_plates(self):
        mesh = Mesh(self.house)
        mesh.box((11, .02, 0), (12, .24, 1), role='slab')
        self.old['slab_0'] = np.concatenate((self.old['slab_0'], mesh.faces('slab_0')))
        self.assertIsNotNone(winter_attics.build(self.parts, self.old, None, group=self.group))

    def test_ground_companions_preserve_other_geometry(self):
        self.old['stair_0'] = self.old['wall_0'].copy()
        for name, bounds in [('SM_DO_Rack_01', (21.28, 23.38)),
                             ('SM_VK_Farm_WoodStorage', (21.12, 23.77)),
                             ('SM_VK_HS_Campsite_01', (19.53, 25.54))]:
            with self.subTest(name=name):
                part = {'name': name, 'transform': [1, 0, 0, 1, 5127, 7413],
                        'vertical_bounds_m': bounds}
                parts = self.parts + [part]
                self.assertTrue(winter_attics.matches('vikendi', parts))
                result = winter_attics.build(parts, self.old, None, group=self.group)
                self.assertIsNotNone(result)
                self.assertNotIn('slab_2', result)
                for key in self.old.keys() - {'slab_2'}:
                    np.testing.assert_array_equal(self.old[key], result[key])
                elevated = {**part, 'vertical_bounds_m': (27, 30)}
                self.assertIsNone(winter_attics.build(self.parts + [elevated], self.old, None, group=self.group))
                self.assertIsNone(winter_attics.build(self.parts + [{k: v for k, v in part.items() if k != 'vertical_bounds_m'}], self.old, None, group=self.group))

    def test_reject_unknown_and_multiple_companions(self):
        part = {'name': 'SM_DO_Rack_01', 'transform': [1, 0, 0, 1, 5127, 7413]}
        self.assertFalse(winter_attics.matches('vikendi', self.parts + [part, part]))
        unknown = {**part, 'name': 'SM_VK_HS_L_Residential_06'}
        self.assertFalse(winter_attics.matches('vikendi', self.parts + [unknown]))

    def test_transform_and_height_guards(self):
        for transform in ([1, 0, 0, 1, 5121],
                          [1, 0, 0, 1, float('nan'), 7407],
                          [0, 1, -1, 0, 5123, 7407.35]):
            with self.subTest(transform=transform):
                parts = list(self.parts)
                parts[1] = {**parts[1], 'transform': transform}
                self.assertFalse(winter_attics.matches('vikendi', parts))
        for height in (float('nan'), 30.0):
            with self.subTest(height=height):
                parts = list(self.parts)
                parts[2] = {**parts[2], 'origin_height_m': height}
                self.assertIsNone(winter_attics.build(parts, self.old, None, group=self.group))


if __name__ == '__main__':
    unittest.main()

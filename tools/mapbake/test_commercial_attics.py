import unittest

import numpy as np
import commercial_attics as subject


def clear_group():
    return {"doors": [], "details": [], "fixtures": []}


def sample():
    identity = [1., 0., 0., 1., 100., 200.]
    parts = [{'name': name, 'transform': identity.copy()}
             for name, count in subject.NAMES.items() for _ in range(count)]
    house = next(p for p in parts if p['name'] == subject.HOUSE)
    house.update(origin_height_m=20., sections=[{'height_m': 20 + x} for x in subject.CUTS])
    chimney = next(p for p in parts if p['name'] == subject.CHIMNEY)
    chimney.update(transform=[0., -1., 1., 0., 101.16, 194.99], origin_height_m=33.01)
    old = {}
    for i, top in enumerate(subject.SLABS):
        triangle = np.array([[99, 20 + top, 199], [101, 20 + top, 199],
                             [99, 20 + top, 201]], dtype='<f4')
        old[f'slab_{i - 1}'] = np.tile(triangle, (144, 1, 1))
    old['wall_0'] = np.ones((1, 3, 3), dtype='<f4')
    old['wall_3'] = np.full((1, 3, 3), 3, dtype='<f4')
    old['wall_4'] = np.full((1, 3, 3), 4, dtype='<f4')
    old['roof_4'] = np.full((1, 3, 3), 5, dtype='<f4')
    return parts, old


class CommercialAtticsTest(unittest.TestCase):
    def test_removes_only_chimney_plate(self):
        parts, old = sample()
        result = subject.build(parts, old, None, group=clear_group())
        self.assertEqual((set(old) - {'slab_4', 'wall_4', 'roof_4'}) | {'roof_3'}, set(result))
        np.testing.assert_array_equal(np.concatenate([old['wall_3'], old['wall_4']]), result['wall_3'])
        self.assertIs(old['roof_4'], result['roof_3'])
        self.assertIs(old['wall_0'], result['wall_0'])
        self.assertIs(old['slab_3'], result['slab_3'])

    def test_representative_commercial_family_preserves_geometry(self):
        parts, old = sample()
        house = next(p for p in parts if p['name'] == subject.HOUSE)
        chimney = next(p for p in parts if p['name'] == subject.CHIMNEY)
        for part in parts:
            part['transform'][4:] = [5791.81, 6500.05]
        house['transform'] = [.9951, -.0993, .0993, .9951, 5791.81, 6500.05]
        house['origin_height_m'] = 44.04
        house['sections'] = [{'height_m': 44.04 + x} for x in subject.CUTS]
        chimney['transform'] = [-.0993, -.9951, .9951, -.0993, 5792.47, 6494.95]
        chimney['origin_height_m'] = 57.05
        for name in old:
            old[name] = old[name] + np.array([5691.81, 24.04, 6300.05], dtype='<f4')
        group = clear_group()
        group['doors'] = [{'height_m': 44.60}, {'height_m': 48.09}]
        result = subject.build(parts, old, None, group=group)
        self.assertIsNotNone(result)
        self.assertNotIn('slab_4', result)
        np.testing.assert_array_equal(result['wall_3'], np.concatenate((old['wall_3'], old['wall_4'])))
        np.testing.assert_array_equal(result['roof_3'], old['roof_4'])
        for name in ('wall_0', 'slab_-1', 'slab_0', 'slab_1', 'slab_2', 'slab_3'):
            np.testing.assert_array_equal(result[name], old[name])
        group['doors'].append({'height_m': 57.05})
        self.assertIsNone(subject.build(parts, old, None, group=group))

    def test_lower_facilities_and_stair_landings_are_preserved(self):
        parts, old = sample()
        for layer in ('slab_1', 'slab_2'):
            extra = old[layer][:20].copy()
            extra[:, :, 0] += 3
            old[layer] = np.concatenate((old[layer], extra))
        group = clear_group()
        group['details'] = [{'name': 'SM_DO_Town_Commercial_01_Stair_2F',
                             'vertical_bounds_m': [24., 27.5]}]
        group['fixtures'] = [{'name': 'WindowFrame', 'vertical_bounds_m': [27.92, 30.12]}]
        result = subject.build(parts, old, None, group=group)
        self.assertIsNotNone(result)
        self.assertIs(result['slab_1'], old['slab_1'])
        self.assertIs(result['slab_2'], old['slab_2'])
        group['fixtures'].append({'name': 'unknown', 'vertical_bounds_m': [32.5, 33.5]})
        self.assertIsNone(subject.build(parts, old, None, group=group))

    def test_requires_group_and_preserves_access(self):
        parts, old = sample()
        self.assertIsNone(subject.build(parts, old, None))
        for key, entry in (
            ('doors', {'height_m': 33.01}),
            ('details', {'name': 'stair', 'origin_height_m': 33.01}),
            ('fixtures', {'name': 'balcony', 'vertical_bounds_m': [32., 34.]}),
        ):
            group = clear_group()
            group[key].append(entry)
            self.assertIsNone(subject.build(parts, old, None, group=group))

    def test_unknown_fixture_and_occupied_roof_layer_are_untouched(self):
        parts, old = sample()
        group = clear_group()
        group['fixtures'].append({'name': 'unknown', 'origin_height_m': 10.})
        self.assertIsNone(subject.build(parts, old, None, group=group))
        old['roof_3'] = old['roof_4']
        self.assertIsNone(subject.build(parts, old, None, group=clear_group()))

    def test_lower_door_does_not_block_change(self):
        parts, old = sample()
        group = clear_group()
        group['doors'].append({'height_m': 20.56})
        self.assertIsNotNone(subject.build(parts, old, None, group=group))

    def test_rejects_mixed_and_other_maps(self):
        parts, old = sample()
        self.assertFalse(subject.matches('rondo', parts))
        parts.append({'name': 'unknown', 'transform': [1, 0, 0, 1, 100, 200]})
        self.assertFalse(subject.matches('vikendi', parts))
        self.assertIsNone(subject.build(parts, old, None, group=clear_group()))

    def test_rejects_real_top_floor(self):
        parts, old = sample()
        next(p for p in parts if p['name'] == subject.HOUSE)['sections'].append({'height_m': 33.01})
        self.assertIsNone(subject.build(parts, old, None, group=clear_group()))

    def test_rejects_changed_footprint(self):
        parts, old = sample()
        old['slab_4'] = old['slab_4'].copy()
        old['slab_4'][:, :, 0] += 1
        self.assertIsNone(subject.build(parts, old, None, group=clear_group()))


if __name__ == '__main__':
    unittest.main()

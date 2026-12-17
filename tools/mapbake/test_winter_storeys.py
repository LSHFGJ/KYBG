import unittest

import numpy as np

import winter_storeys as storeys


def fixture():
    body = dict(name='SM_VK_HS_Residential_02',
                transform=[0, -1, 1, 0, 2408.65, 3581.84],
                origin_height_m=50.44,
                sections=[dict(height_m=z) for z in (50.94, 54.44, 57.44)])
    chimney = dict(name='SM_DO_Chimney_01',
                   transform=[0, 1, -1, 0, 2407.36, 3573.58],
                   sections=[dict(height_m=59.8)])
    closet = dict(name='SM_DO_Closet', transform=[0, -1, 1, 0, 2407.51, 3578.34],
                  sections=[dict(height_m=51.06)])
    trim = [dict(name='DO_Roof_Deco02', transform=[1, 0, 0, 1, 2408, 3581],
                 sections=[]) for _ in range(50)]
    parts = [body, chimney, closet, *trim]
    group = dict(doors=[dict(height_m=50.98)], storeys=[
        dict(level=i, base=z, parts=[p], doors=[])
        for i, (z, p) in enumerate(zip((50.98, 54.44, 57.44, 59.8),
                                       (body, body, body, chimney)))])
    def tri(z):
        return np.array([[[2400, z, 3570], [2401, z, 3570],
                          [2400, z, 3571]]], dtype='<f4')
    def plate(z):
        return np.array([[[2400, z, 3570], [2400, z, 3594], [2415, z, 3570]],
                         [[2415, z, 3570], [2400, z, 3594], [2415, z, 3594]]], dtype='<f4')
    old = {f'slab_{i}': plate(z) for i, z in enumerate((50.98, 54.44, 57.44, 59.8))}
    old.update(wall_0=tri(51), roof_3=tri(61), stair_0=tri(54.44))
    return parts, old, group


class WinterStoreysTests(unittest.TestCase):
    def test_remove_only_chimney_plate(self):
        parts, old, group = fixture()
        self.assertTrue(storeys.matches('vikendi', parts))
        result = storeys.build(parts, old, None, group=group)
        self.assertNotIn('slab_3', result)
        self.assertIn('slab_3', old)
        self.assertEqual(set(old) - {'slab_3'}, set(result))
        for key in result:
            np.testing.assert_array_equal(old[key], result[key])

    def test_relocated_rotated_same_layout(self):
        parts, old, group = fixture()
        angle = .47
        rotation = np.array([[np.cos(angle), np.sin(angle)],
                             [-np.sin(angle), np.cos(angle)]])
        origin = np.array(parts[0]['transform'][4:])
        for part in parts:
            transform = np.asarray(part['transform'], dtype=float)
            matrix = transform[:4].reshape(2, 2) @ rotation
            point = (transform[4:] - origin) @ rotation + [3200, 6000]
            part['transform'] = [*matrix.ravel(), *point]
        for layer, faces in old.items():
            faces[:, :, [0, 2]] = (faces[:, :, [0, 2]] - origin) @ rotation + [3200, 6000]
        self.assertTrue(storeys.matches('vikendi', parts))
        self.assertIsNotNone(storeys.build(parts, old, None, group=group))

    def test_reject_other_chimney_layout(self):
        parts, _, _ = fixture()
        parts[1]['transform'][4] += 1
        self.assertFalse(storeys.matches('vikendi', parts))

    def test_reject_bad_matrices_and_closet_placement(self):
        parts, _, _ = fixture()
        parts[0]['transform'][0] = .2
        self.assertFalse(storeys.matches('vikendi', parts))
        parts, _, _ = fixture()
        parts[2]['transform'][4] += 1
        self.assertFalse(storeys.matches('vikendi', parts))
        parts, _, _ = fixture()
        parts[-1]['transform'][0] = float('nan')
        self.assertFalse(storeys.matches('vikendi', parts))

    def test_reject_invalid_slabs(self):
        parts, old, group = fixture()
        changed = dict(old, slab_2=old['slab_1'])
        self.assertIsNone(storeys.build(parts, changed, None, group=group))
        changed = dict(old, slab_1=np.empty((0, 3, 3), dtype='<f4'))
        self.assertIsNone(storeys.build(parts, changed, None, group=group))
        changed = dict(old)
        changed['slab_3'] = old['slab_3'].copy()
        changed['slab_3'][0, 0, 0] = np.nan
        self.assertIsNone(storeys.build(parts, changed, None, group=group))

    def test_reject_uncertain_access_and_real_floor(self):
        parts, old, group = fixture()
        self.assertIsNone(storeys.build(parts, old, None, group=None))
        access = dict(old, stair_1=old['slab_3'])
        self.assertIsNone(storeys.build(parts, access, None, group=group))
        small = dict(old, slab_3=old['wall_0'])
        self.assertIsNone(storeys.build(parts, small, None, group=group))
        access = dict(old, balcony_2=old['slab_3'])
        self.assertIsNone(storeys.build(parts, access, None, group=group))
        group['doors'].append(dict(height_m=59.8))
        self.assertIsNone(storeys.build(parts, old, None, group=group))
        group['doors'].pop()
        group['doors'].append(dict(height_m=58.9))
        self.assertIsNone(storeys.build(parts, old, None, group=group))
        group['doors'].pop()
        group['storeys'][3]['parts'].append(parts[0])
        self.assertIsNone(storeys.build(parts, old, None, group=group))

    def test_reject_other_groups(self):
        parts, old, group = fixture()
        self.assertFalse(storeys.matches('erangel', parts))
        self.assertFalse(storeys.matches('vikendi', parts[1:]))
        self.assertTrue(storeys.matches('vikendi', parts[:-1]))
        mixed = parts + [dict(name='SM_VK_HS_Residential_06', transform=[1, 0, 0, 1, 0, 0])]
        self.assertFalse(storeys.matches('vikendi', mixed))
        self.assertFalse(storeys.matches('vikendi', parts[:-2]))
        moved = [dict(p) for p in parts]
        moved[-1]['transform'] = [1, 0, 0, 1, 0, 0]
        self.assertFalse(storeys.matches('vikendi', moved))
        self.assertIsNone(storeys.build(parts, {k: v for k, v in old.items() if k != 'slab_2'},
                                        None, group=group))


if __name__ == '__main__':
    unittest.main()

import unittest

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

import prison_sheds


def fixture():
    body = {'name': 'SM_BaltIc_Prison_WareHouse01',
            'transform': [1, 0, 0, 1, 6231.04, 3753.97],
            'origin_height_m': 24.,
            'local_bounds_m': [-13, -5.67, -4, 13, 5.64, 5.31]}
    points = [(-4.6, 4.62)] * 19 + [(-3.65, 5.08)] * 14
    points += [(-2.25, 5.24)] * 12 + [(-.74, 5.04)] * 2
    points += [(1.28, 4.76)] * 2 + [(3.13, 4.51)] * 2 + [(4.65, 4.27)] * 15
    names = ['01'] * 22 + ['02'] * 24 + ['03'] * 20
    sheets = [{'name': 'SM_Baltic_Roof_Sheet_' + n,
               'transform': [0, -1, 1, 0, 6219 + i % 13 * 2, 3753.97 + z],
               'origin_height_m': 24 + h} for i, (n, (z, h)) in enumerate(zip(names, points))]
    beds = [{'name': 'SM_Baltic_Prison_Cell_Bed_01',
             'transform': [1, 0, 0, 1, 6231, 3754]} for _ in range(7)]
    return [body, *sheets, *beds]


def old_geometry():
    x, z = 6231.04, 3753.97
    roof = np.array([[[x-13, 29.33, z-5.67], [x+13, 29.33, z-5.67],
                      [x+13, 29.33, z+5.64]],
                     [[x-13, 29.33, z-5.67], [x+13, 29.33, z+5.64],
                      [x-13, 29.33, z+5.64]],
                     [[x-13, 29.01, z-5.67], [x-13, 29.01, z+5.64],
                      [x+13, 29.01, z+5.64]]], dtype='<f4')
    walls = np.array([[[x-12, 24, z-5], [x-12, 29.31, z-5], [x+12, 29.31, z-5]],
                      [[x-12, 24, z], [x-12, 26, z], [x-10, 26, z]]], dtype='<f4')
    return {'roof_0': roof, 'wall_0': walls, 'slab_0': walls[1:]}


class PrisonShedsTest(unittest.TestCase):
    def test_fit_changes_cap_clips_upper_wall_and_preserves_lower_geometry(self):
        parts, old = fixture(), old_geometry()
        self.assertTrue(prison_sheds.matches('erangel', parts))
        result = prison_sheds.build(parts, old, None)
        self.assertIsNotNone(result)
        roof = result['roof_0']
        self.assertLess(float(roof[:, :, 1].min()), 29)
        self.assertGreater(float(roof[:, :, 1].max()), 29.25)
        def footprint(faces):
            return unary_union([Polygon(t[:, [0, 2]]) for t in faces])
        self.assertLess(footprint(old['roof_0']).symmetric_difference(footprint(roof)).area, .02)
        np.testing.assert_array_equal(old['slab_0'], result['slab_0'])
        self.assertTrue(any(np.array_equal(face, old['wall_0'][1]) for face in result['wall_0']))
        self.assertLess(float(result['wall_0'][:, :, 1].max()), 29.31)
        self.assertTrue(np.all(np.linalg.norm(np.cross(roof[:, 1]-roof[:, 0], roof[:, 2]-roof[:, 0]), axis=1) > 1e-6))

    def test_mixed_or_wrong_map_rejected(self):
        parts = fixture()
        self.assertFalse(prison_sheds.matches('vikendi', parts))
        self.assertFalse(prison_sheds.matches('erangel', parts + [{'name': 'SM_BaltIc_Prison_OutWall03', 'transform': [1, 0, 0, 1, 6202.73, 3725.43]}]))

    def test_fit_rejects_flat_and_missing_opposite_slope(self):
        parts = fixture()
        for p in parts[1:67]:
            p['origin_height_m'] = 29
        self.assertIsNone(prison_sheds.build(parts, old_geometry(), None))
        parts = fixture()
        for p in parts[1:67]:
            p['transform'][5] = 3753.97 - abs(p['transform'][5] - 3753.97)
        self.assertIsNone(prison_sheds.build(parts, old_geometry(), None))
        parts = fixture()
        for p in parts[1:34]:
            p['origin_height_m'] += .8
        self.assertIsNone(prison_sheds.build(parts, old_geometry(), None))


if __name__ == '__main__':
    unittest.main()

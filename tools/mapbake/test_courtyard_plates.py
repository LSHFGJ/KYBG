import unittest

import numpy as np
from shapely.geometry import Point

from forms import prism
import courtyard_plates as plates


def parts():
    shell = {'name': 'SM_NE_HS_Residential_01_S',
             'transform': [0, 1, -1, 0, 4041.32, 2683.95],
             'origin_height_m': 6.64,
             'sections': [{'height_m': 7.29}, {'height_m': 10.29}]}
    chimney = {'name': 'SM_DO_Chimney_02',
               'transform': [-1, 0, 0, -1, 4032.52, 2680.95],
               'origin_height_m': 12.11, 'sections': [{'height_m': 12.11}]}
    others = [{'name': name, 'transform': [1, 0, 0, 1, 4040, 2684]}
              for name in ['SM_NE_Furniture_02', 'SM_NE_HS_Roof_01'] +
              ['SM_NE_Roof_Deco03'] * 30]
    return [shell, chimney, *others]


def layers():
    poly = Point(4036, 2684).buffer(5, quad_segs=6)
    return {f'slab_{i}': prism(poly, bottom=h-.22, top=h)
            for i, h in enumerate([7.33, 10.29, 12.11])}


class CourtyardPlatesTest(unittest.TestCase):
    def test_remove_chimney_level_only(self):
        old = layers()
        old['wall_0'] = prism(Point(4036, 2684).buffer(2), bottom=7, top=13)
        result = plates.build(parts(), old, None)
        self.assertTrue(plates.matches('rondo', parts()))
        self.assertEqual({'slab_0', 'slab_1', 'wall_0'}, set(result))
        for key in result:
            np.testing.assert_array_equal(old[key], result[key])

    def test_reject_real_shell_level_and_mixed_family(self):
        p = parts()
        p[0]['sections'].append({'height_m': 12.11})
        self.assertIsNone(plates.build(p, layers(), None))
        p = parts()
        p.append({'name': 'SM_NE_Stair_01', 'transform': [1, 0, 0, 1, 4036, 2684]})
        self.assertFalse(plates.matches('rondo', p))
        self.assertFalse(plates.matches('erangel', parts()))

    def test_reject_other_plate_or_chimney_placement(self):
        p = parts()
        p[1]['transform'][4] += 3
        self.assertFalse(plates.matches('rondo', p))
        old = layers()
        old['slab_2'] = prism(Point(4036, 2684).buffer(3, quad_segs=6),
                              bottom=11.89, top=12.11)
        self.assertIsNone(plates.build(parts(), old, None))

    def test_real_mixed_family_preserves_shell_floor(self):
        p = parts()
        p[0]['transform'] = [0, -1, 1, 0, 3237.32, 3958.4]
        p[0]['origin_height_m'] = 12.67
        p[0]['sections'] = [{'height_m': 13.32}, {'height_m': 16.32}]
        p.extend({'name': name, 'transform': [1, 0, 0, 1, 0, 0]}
                 for name in ['SM_NE_HS_Residential_02_M',
                              'SM_NE_HS_Residential_02_ExtFloor',
                              'SM_NE_Concrete_Floor_02', 'SM_DO_Chimney_02'])
        old = {'slab_-1': prism(Point(3230, 3956).buffer(3), bottom=10.01, top=10.23)}
        self.assertFalse(plates.matches('rondo', p))
        self.assertIsNone(plates.build(p, old, None))
        self.assertAlmostEqual(10.23, float(old['slab_-1'][:, :, 1].max()), places=2)


if __name__ == '__main__':
    unittest.main()

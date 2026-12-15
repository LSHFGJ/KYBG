import unittest

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

import adjacent_floors as floors
from forms import prism

HOUSE = [(775.631526, 4368.54645), (765.025026, 4357.93995),
         (764.968458, 4357.996518), (764.91189, 4357.93995),
         (752.877048, 4369.974792), (763.561329, 4380.659073),
         (769.451472, 4374.76893), (769.331265, 4374.648722),
         (769.430259, 4374.747717)]
NEIGHBOUR = [(779.303219, 4362.048963), (779.52242, 4361.81562),
             (770.54225, 4352.83545), (769.83515, 4353.54255),
             (769.347251, 4353.054651), (764.574326, 4357.827576),
             (765.062225, 4358.315475), (764.88545, 4358.49225),
             (773.86562, 4367.47242), (774.07775, 4367.274432)]


def fixture():
    parts = [
        {'name': 'SM_Tiger_Town_12', 'transform': [-.7071, .7071, -.7071, -.7071, 760.74, 4368.9],
         'origin_height_m': 10.6, 'local_bounds_m': [-10.78, -10.31, -5, 6.32, 4.8, 9.5], 'outlines': [HOUSE]},
        {'name': 'SM_Tiger_Town_05_B1', 'transform': [-.7071, .7071, -.7071, -.7071, 772.31, 4360.26],
         'origin_height_m': 10.1, 'outlines': [NEIGHBOUR]},
        {'name': 'Heaven_CabinetFloor02', 'transform': [.7071, -.7071, .7071, .7071, 774.13, 4358.33]},
        {'name': 'Heaven_CabinetFloor02', 'transform': [.7071, .7071, -.7071, .7071, 775.79, 4359.35]},
    ]
    slab = prism(Polygon(HOUSE).union(Polygon(NEIGHBOUR)), bottom=16.88, top=17.1)
    return parts, {'slab_2': slab, 'slab_1': slab.copy(), 'roof_2': slab.copy()}


def top_plan(faces):
    polys = [Polygon(t[:, [0, 2]]) for t in faces if np.ptp(t[:, 1]) < .001]
    return unary_union(polys)


class AdjacentFloorsTest(unittest.TestCase):
    def test_cuts_neighbour_only(self):
        parts, old = fixture()
        result = floors.build(parts, old, None)
        plan = top_plan(result['slab_2'])
        house, neighbour = Polygon(HOUSE), Polygon(NEIGHBOUR)
        self.assertLess(plan.symmetric_difference(house).area, 1)
        self.assertLess(plan.intersection(neighbour.difference(house)).area, .1)
        self.assertGreater(top_plan(old['slab_2']).difference(plan).area, 99)
        self.assertAlmostEqual(16.88, float(result['slab_2'][:, :, 1].min()), places=2)
        self.assertAlmostEqual(17.1, float(result['slab_2'][:, :, 1].max()), places=2)
        self.assertEqual(np.dtype('<f4'), result['slab_2'].dtype)
        a, b, c = result['slab_2'].transpose(1, 0, 2)
        self.assertTrue(np.all(np.linalg.norm(np.cross(b - a, c - a), axis=1) > 0))
        for key in ('slab_1', 'roof_2'):
            self.assertIs(old[key], result[key])

    def test_rejects_unreviewed_combinations(self):
        parts, old = fixture()
        self.assertFalse(floors.matches('rondo', parts))
        parts[1]['transform'] = list(parts[0]['transform'])
        self.assertFalse(floors.matches('taego', parts))
        self.assertIsNone(floors.build(parts, old, None))
        parts, old = fixture()
        parts.append({'name': 'unknown', 'transform': parts[0]['transform']})
        self.assertFalse(floors.matches('taego', parts))
        parts, old = fixture()
        old['slab_2'] = old['slab_2'] + [0, 1, 0]
        self.assertIsNone(floors.build(parts, old, None))


if __name__ == '__main__':
    unittest.main()

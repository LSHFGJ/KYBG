"""A warehouse floor stays visible in a cutaway without changing its mesh."""
import unittest
from collections import Counter

import numpy as np
from shapely.geometry import box

from forms import prism
from survey import heights
import warehouse_pads as pads


def fixture():
    plan = box(10., 10., 36., 60.5)
    floor = dict(name=pads.FLOOR, outlines=[list(plan.exterior.coords)],
                 vertical_bounds_m=[1.21, 7.12], local_bounds_m=pads.BOUNDS)
    cap = prism(plan, bottom=6.82, top=7.14)
    elsewhere = cap + np.array([26.1, 0., 0.], dtype='<f4')
    raised = cap + np.array([0., 3., 0.], dtype='<f4')
    return floor, dict(roof_1=np.concatenate((cap, elsewhere, raised)), slab_0=elsewhere)


def triangles(mesh):
    return Counter(t.tobytes() for faces in mesh.values() for t in faces)


class PadTests(unittest.TestCase):
    def test_only_the_matching_cap_moves_and_existing_floors_are_kept(self):
        floor, old = fixture()
        actual = pads.relabel([floor], old)
        self.assertEqual(triangles(old), triangles(actual))
        self.assertAlmostEqual(heights(actual['slab_0'], np.array([[11., 24.]]))[0], 7.14, places=3)
        self.assertEqual(len(actual['slab_0']), 2*len(old['slab_0']))
        self.assertAlmostEqual(float(actual['roof_1'][:, :, 1].max()), 10.14, places=3)
        self.assertIs(actual, pads.relabel([floor], actual))

    def test_missing_edge_or_unverified_height_preserves_the_original(self):
        floor, old = fixture()
        roof = old['roof_1']
        top = np.flatnonzero(np.isclose(roof[:, :, 1], 7.14).all(axis=1))
        broken = dict(old, roof_1=np.delete(roof, top[0], axis=0))
        self.assertIs(broken, pads.relabel([floor], broken))
        shifted = dict(floor, vertical_bounds_m=[1.21, 7.92])
        self.assertIs(old, pads.relabel([shifted], old))
        self.assertFalse(pads.matches('sanhok', [floor, dict(name='nearby house')]))
        self.assertFalse(pads.matches('erangel', [floor]))

import unittest
import numpy as np
from forms import Mesh
import porch_floors


class PorchFloorsTest(unittest.TestCase):
    def setUp(self):
        self.parts = [
            {'name': 'Kiki_Rural_03', 'transform': [1, 0, 0, 1, 100, 200], 'origin_height_m': 40},
            {'name': 'Kiki_Bathroom_Shower_01', 'transform': [-1, 0, 0, -1, 99.38, 203.53]},
        ]
        self.old = {}
        for key, bottom in [('slab_2', .33), ('slab_3', 4.33), ('slab_1', 7.78)]:
            mesh = Mesh(self.parts[0])
            mesh.box((-2, bottom, 8), (2, bottom + .22, 12), role='slab')
            self.old[key] = mesh.faces('slab_0')
        self.old['wall_0'] = self.old['slab_2']
        mesh = Mesh(self.parts[0])
        mesh.box((-2, 8, 8), (2, 12.85, 12), role='wall')
        mesh.box((-2, 12.55, 8), (2, 12.87, 12), role='roof')
        self.old['wall_3'] = mesh.faces('wall_0')
        self.old['roof_3'] = mesh.faces('roof_0')

    def test_height_classification_and_closed_cut(self):
        result = porch_floors.build(self.parts, self.old, None)
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(self.old['slab_2'], result['slab_2'])
        np.testing.assert_array_equal(self.old['slab_3'], result['slab_3'])
        np.testing.assert_array_equal(self.old['wall_0'], result['wall_0'])
        slab = result['slab_1']
        self.assertEqual(np.dtype('<f4'), slab.dtype)
        self.assertLessEqual(float(slab[:, :, 2].max()), 209.341)
        caps = slab[np.all(np.abs(slab[:, :, 2] - 209.34) < .001, axis=1)]
        self.assertGreaterEqual(len(caps), 2)
        self.assertAlmostEqual(.88, float(np.linalg.norm(np.cross(caps[:, 1]-caps[:, 0], caps[:, 2]-caps[:, 0]), axis=1).sum()/2), places=3)
        self.assertTrue(np.all(np.linalg.norm(np.cross(slab[:, 1]-slab[:, 0], slab[:, 2]-slab[:, 0]), axis=1) > 0))

    def test_upper_envelope_follows_supported_body(self):
        result = porch_floors.build(self.parts, self.old, None)
        self.assertIsNotNone(result)
        self.assertLessEqual(float(result['wall_3'][:, :, 2].max()), 209.341)
        self.assertLessEqual(float(result['roof_3'][:, :, 2].max()), 209.841)
        for name in ('wall_0', 'slab_2', 'slab_3'):
            np.testing.assert_array_equal(self.old[name], result[name])
        self.assertTrue(all(len(result[k]) for k in ('wall_3', 'roof_3')))

    def test_upper_wall_opening_stays_open(self):
        mesh = Mesh(self.parts[0])
        mesh.box((-3, 8, 8), (-1, 12.85, 12), role='wall')
        mesh.box((1, 8, 8), (3, 12.85, 12), role='wall')
        old = dict(self.old)
        old['wall_3'] = mesh.faces('wall_0')
        result = porch_floors.build(self.parts, old, None)
        self.assertIsNotNone(result)
        x = result['wall_3'][:, :, 0]
        self.assertTrue(np.all((x <= 99).all(axis=1) | (x >= 101).all(axis=1)))

    def test_rejects_unrecognized_upper_roof(self):
        old = dict(self.old)
        old['roof_3'] = old['roof_3'] + np.array([0, 1, 0], dtype='<f4')
        self.assertIsNone(porch_floors.build(self.parts, old, None))

    def test_cut_cap_preserves_gap(self):
        mesh = Mesh(self.parts[0])
        mesh.box((-3, 7.78, 8), (-1, 8, 12), role='slab')
        mesh.box((1, 7.78, 8), (3, 8, 12), role='slab')
        old = dict(self.old)
        old['slab_1'] = mesh.faces('slab_0')
        result = porch_floors.build(self.parts, old, None)
        self.assertIsNotNone(result)
        slab = result['slab_1']
        caps = slab[np.all(np.abs(slab[:, :, 2] - 209.34) < .001, axis=1)]
        self.assertEqual(4, len(caps))
        self.assertTrue(np.all((caps[:, :, 0] <= 99).all(axis=1)
                               | (caps[:, :, 0] >= 101).all(axis=1)))

    def test_single_house_with_shifted_ground(self):
        old = dict(self.old)
        old['slab_2'] = old['slab_2'] - np.array([0, .05, 0], dtype='<f4')
        result = porch_floors.build(self.parts[:1], old, None)
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(old['slab_2'], result['slab_2'])
        self.assertLessEqual(float(result['slab_1'][:, :, 2].max()), 209.341)

    def test_rejects_unknown_or_missing_floor(self):
        missing = dict(self.old)
        del missing['slab_3']
        self.assertIsNone(porch_floors.build(self.parts, missing, None))
        empty = dict(self.old)
        empty['slab_1'] = np.empty((0, 3, 3), dtype='<f4')
        self.assertIsNone(porch_floors.build(self.parts, empty, None))
        unknown = dict(self.old)
        unknown['slab_1'] = unknown['slab_1'] + np.array([0, 1, 0], dtype='<f4')
        self.assertIsNone(porch_floors.build(self.parts, unknown, None))

    def test_rejects_mixed_and_other_maps(self):
        self.assertFalse(porch_floors.matches('rondo', self.parts))
        mixed = self.parts + [{'name': 'Kiki_BC_Rural_01_ConcretePatio', 'transform': [1, 0, 0, 1, 0, 0]}]
        self.assertFalse(porch_floors.matches('deston', mixed))
        self.assertIsNone(porch_floors.build(mixed, self.old, None))


if __name__ == '__main__':
    unittest.main()

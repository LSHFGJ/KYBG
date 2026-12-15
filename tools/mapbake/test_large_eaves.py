import unittest
import json
from types import SimpleNamespace

import numpy as np
from shapely.geometry import Polygon

import large_eaves


def part(x=1880.55, z=2798.49, h=8.94):
    return {'name': 'SM_DES_Town_Roof_Sheet_03',
            'transform': [-.829, 2.154, -2.032, -.782, x, z],
            'origin_height_m': h, 'local_bounds_m': [-1.32, -.81, -.07, 1.33, .81, .05],
            'outlines': [[(x-2, z-2), (x+2, z-2), (x+2, z+2), (x-2, z+2)]]}


class Field:
    def __init__(self, raw=8.94):
        self.raw = raw

    def sample(self, x, z, *, raw):
        return self.raw if raw else 1.5


def support(x=1882.4, z=2798.3, h=8.94):
    return np.array([[[x, 1.5, z], [x, h, z], [x, h, z+.5]]], dtype='<f4')


class TestEaves(unittest.TestCase):
    def test_adjacent_same_height_restored(self):
        anchor = part()
        neighbor = part(1884.50, 2798.49, 8.86)
        result = large_eaves.restore([anchor, neighbor], {'wall_0': support()}, Field())
        self.assertIsNotNone(result)
        self.assertEqual('<f4', result['roof_0'].dtype.str)
        self.assertTrue(np.isfinite(result['roof_0']).all())
        self.assertTrue(np.allclose(result['roof_0'][:, :, 1], 8.94))
        faces = result['roof_0']
        self.assertTrue((np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])[:, 1] > 0).all())

    def test_existing_projection_removed(self):
        anchor = part()
        neighbor = part(1884.50, 2798.49, 8.86)
        face = np.array([[[1878, 8.94, 2796], [1881, 8.94, 2796],
                          [1881, 8.94, 2801]],
                         [[1878, 8.94, 2796], [1881, 8.94, 2801],
                          [1878, 8.94, 2801]]], dtype='<f4')
        result = large_eaves.restore([anchor, neighbor], {'roof_0': face, 'wall_0': support()}, Field())
        self.assertIsNotNone(result)
        covered = Polygon([(1878, 2796), (1881, 2796), (1881, 2801), (1878, 2801)])
        for triangle in result['roof_0']:
            self.assertLess(covered.intersection(Polygon(triangle[:, ::2])).area, .001)

    def test_reject_disconnected_height_and_wrong_map(self):
        anchor = part()
        self.assertIsNone(large_eaves.restore([anchor, part(1890, 2798.49)], {}, Field()))
        self.assertIsNone(large_eaves.restore([anchor, part(1884.5, 2798.49, 10)], {}, Field()))
        self.assertIsNone(large_eaves.restore([anchor, part(1884.5, 2798.49)], {}, Field(7)))
        self.assertFalse(large_eaves.matches('taego', [anchor]))
        small = part()
        small['transform'] = [1.3, 0, 0, 1.3, 1880, 2798]
        self.assertFalse(large_eaves.matches('sanhok', [small]))
        self.assertIsNone(large_eaves.restore([small, anchor], {}, Field()))

    def test_unrelated_high_roof_and_other_location(self):
        anchor = part(100, 100, 12)
        anchor['key'] = 'anchor'
        neighbor = part(103.95, 100, 12.05)
        neighbor['key'] = 'neighbor'
        other = part(100, 100, 16)
        other['key'] = 'other'
        self.assertIsNone(large_eaves._choose(anchor, [neighbor, other]))
        self.assertIsNotNone(large_eaves.restore([anchor, neighbor], {'wall_0': support(101.85, 100, 12)}, Field(12)))

    def test_unbuilt_support_and_intersecting_wall_rejected(self):
        anchor, neighbor = part(), part(1884.5, 2798.49, 8.86)
        self.assertIsNone(large_eaves.restore([anchor, neighbor], {}, Field()))
        collision = support(1881.5, 2798.3, 10)
        walls = np.concatenate((support(), collision))
        self.assertIsNone(large_eaves.restore([anchor, neighbor], {'wall_0': walls}, Field()))

    def test_different_neighbor_surface_rejected(self):
        class SlopedField(Field):
            def sample(self, x, z, *, raw):
                return (9.5 if x > 1884 else 8.94) if raw else 1.5

        anchor, neighbor = part(), part(1884.5, 2798.49, 8.86)
        self.assertIsNone(large_eaves.restore([anchor, neighbor], {'wall_0': support()}, SlopedField()))

    def test_wall_top_must_touch_patch_and_reach_ground(self):
        anchor, neighbor = part(), part(1884.5, 2798.49, 8.86)
        tilted = np.array([[[1882.4, 1.5, 2798], [1887, 8.94, 2798],
                            [1887, 8.94, 2799]]], dtype='<f4')
        self.assertIsNone(large_eaves.restore([anchor, neighbor], {'wall_0': tilted}, Field()))
        floating = support().copy()
        floating[0, 0, 1] = 5
        self.assertIsNone(large_eaves.restore([anchor, neighbor], {'wall_0': floating}, Field()))

    def test_audit_exports_nearby_source_pillars_and_support_gap(self):
        anchor, neighbor = part(), part(1884.5, 2798.49, 8.86)
        anchor['key'], neighbor['key'] = '7_10/b/1142', '7_10/b/1138'
        rows = [['7_10/b/1112', ['p', 1, 0, 0, 1, 1883, 2798, 6.79, 0, []]],
                ['7_10/b/far', ['p', 1, 0, 0, 1, 1900, 2798, 6.79, 0, []]],
                ['7_10/b/other', ['q', 1, 0, 0, 1, 1883, 2798, 6.79, 0, []]]]
        models = {'p': {'name': 'SM_DES_Rural_WallPillar_01', 'bbox': [-.2, -.2, 0, .2, .2, 4]},
                  'q': {'name': 'unrelated', 'bbox': [-.2, -.2, 0, .2, .2, 4]}}
        job = {'instances': rows, 'families': [['7_10/b/1112', '7_10/b/other']]}
        snapshot = SimpleNamespace(slug='sanhok', field=Field(), jobs={'7_10': job}, models=models)
        report = large_eaves.audit(snapshot, [anchor, neighbor], {})
        self.assertIn('missing_current_support', report['reasons'])
        self.assertEqual('7_10/b/1112', report['source_pillars'][0]['uid'])
        self.assertEqual([1883, 2798, 6.79], report['source_pillars'][0]['anchor_m'])
        self.assertEqual(2, report['source_pillars'][0]['family_size'])
        self.assertEqual(1, len(report['source_pillars']))
        self.assertGreater(report['patch_area_m2'], 2)
        self.assertEqual('Polygon', report['patch']['type'])
        json.dumps(report, allow_nan=False)
        supported = large_eaves.audit(snapshot, [anchor, neighbor], {'wall_0': support()})
        self.assertNotIn('missing_current_support', supported['reasons'])
        collision = np.concatenate((support(), support(1881.5, 2798.3, 10)))
        blocked = large_eaves.audit(snapshot, [anchor, neighbor], {'wall_0': collision})
        self.assertIn('existing_collision', blocked['reasons'])
        snapshot.slug = 'taego'
        self.assertIsNone(large_eaves.audit(snapshot, [anchor, neighbor], {}))


if __name__ == '__main__':
    unittest.main()

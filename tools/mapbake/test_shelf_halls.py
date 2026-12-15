import unittest
from pathlib import Path
import numpy as np
from rebuild import _faces
from shelf_halls import BODY, build, matches, _remove_plate
from snapshot import Snapshot
from tiled_pipeline import architecture
from tiled_pipeline.resources import bounds, parse_key


class ShelfHallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path('target/atlas-input/deston')
        source = Path('target/atlas-glb/deston')
        if not root.exists() or not source.exists():
            raise unittest.SkipTest('offline Deston sample unavailable')
        snap = Snapshot(root, source)
        raw = snap.jobs['10_5']
        data = architecture.realize(raw, snap.models, bounds(parse_key('10_5'), snap.field.origin))
        body = architecture.geometry(data, snap.field)
        group = next(g for g in body['groups'] if any(p['name'] == BODY for p in g['parts']))
        cls.parts = group['parts']
        cls.old = _faces([n for n in body['nodes'] if n['group'] == group['id']], (body['groups'], snap.field))

    def test_match_uses_only_name_and_transform(self):
        parts = [dict(name=p['name'], transform=p['transform']) for p in self.parts]
        self.assertTrue(matches('deston', parts))
        self.assertFalse(matches('miramar', parts))
        self.assertFalse(matches('deston', parts + [dict(name='Unknown', transform=[1, 0, 0, 1, 0, 0])]))

    def test_actual_shelf_plate_removed_other_layers_retained(self):
        body = next(p for p in self.parts if p['name'] == BODY)
        self.assertEqual([-12.54, -23.8, -3.5, 12.54, 23.8, 10.75], body['local_bounds_m'])
        self.assertEqual([5.35, 13.55], [round(s['height_m'], 2) for s in body['sections']])
        shelf = next(p for p in self.parts if p['name'] == 'Kiki_StoreShelves_06')
        height = shelf['sections'][0]['height_m']
        self.assertAlmostEqual(8.8, height)
        new = build(self.parts, self.old)
        changed = [k for k in self.old if k not in new or not np.array_equal(self.old[k], new[k])]
        self.assertEqual(['slab_1'], changed)
        self.assertNotIn('slab_1', new)
        for key in self.old.keys() - {'slab_1'}:
            np.testing.assert_array_equal(self.old[key], new[key])
        for layer in new.values():
            self.assertTrue(np.isfinite(layer).all())
            self.assertTrue((np.linalg.norm(np.cross(layer[:, 1]-layer[:, 0], layer[:, 2]-layer[:, 0]), axis=1) > 0).all())

    def test_small_platform_at_shelf_height_is_not_removed(self):
        platform = np.array([[[0, 8.8, 0], [1, 8.8, 0], [0, 8.8, 1]]], dtype='<f4')
        np.testing.assert_array_equal(platform, _remove_plate(platform, 8.8, 1000))

    def test_body_cut_at_shelf_height_is_preserved(self):
        parts = [dict(p) for p in self.parts]
        body = next(p for p in parts if p['name'] == BODY)
        body['sections'] = list(body['sections']) + [dict(height_m=8.8, source_level=1, segments=[])]
        new = build(parts, self.old)
        np.testing.assert_array_equal(self.old['slab_1'], new['slab_1'])


if __name__ == '__main__':
    unittest.main()

import json
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline.terrain_grid import Field

import dock_complex as dock


def actual_group():
    root = Path('target/atlas-input/sanhok')
    data = json.loads((root/'prepass.json').read_text())['data']
    models = {}
    with (root/'models.pack').open('rb') as stream:
        for offset, length in data['models']['blocks'].values():
            stream.seek(offset)
            models.update(json.loads(stream.read(length)))
    job = next(job for job in data['jobs'] if job['id'] == '12_13')
    with (root/'jobs.pack').open('rb') as stream:
        stream.seek(job['span'][0])
        raw = json.loads(stream.read(job['span'][1]))
    rows = dict(raw['instances'])
    keys = next(f for f in raw['families'] if '13_13/b/2' in f)
    parts = [instance_record(rows[k], models[rows[k][0]], key=k) for k in keys]
    grid = data['field']
    field = Field(np.load(root/'heights.npy', mmap_mode='r'),
                  np.load(root/'surface.npy', mmap_mode='r'), grid['origin'], grid['step'])
    return parts, field


@unittest.skipUnless(Path('target/atlas-input/sanhok/prepass.json').exists(), 'offline source missing')
class DockComplexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts, cls.field = actual_group()

    def test_match_rejects_other_or_modified_groups(self):
        self.assertEqual(114, len(self.parts))
        minimal = [{'name': p['name'], 'transform': p['transform']} for p in self.parts]
        self.assertTrue(dock.matches('sanhok', minimal))
        self.assertFalse(dock.matches('haven', minimal))
        self.assertFalse(dock.matches('sanhok', minimal[:-1]))
        changed = [dict(p) for p in minimal]
        changed[0]['name'] = 'unknown'
        self.assertFalse(dock.matches('sanhok', changed))

    def test_actual_reconstruction(self):
        old = {'wall_0': np.zeros((1, 3, 3), dtype='<f4')}
        result = dock.build(self.parts, old, self.field)
        from survey import heights
        pads = np.array([[3285.47, 3403.06], [3273.69, 3520.27], [3274.09, 3468.1]])
        np.testing.assert_allclose(heights(result['slab_0'], pads), [1.03, 1.10, 1.10], atol=.03)
        self.assertIn('deck_0', result)
        deck = result['deck_0']
        self.assertAlmostEqual(.94, float(deck[:, :, 1].max()), delta=.02)
        normals = np.cross(deck[:, 1]-deck[:, 0], deck[:, 2]-deck[:, 0])
        area = float(np.maximum(normals[:, 1], 0).sum()/2)
        self.assertAlmostEqual(1087.5, area, delta=2)
        roofs = [v for k, v in result.items() if k.startswith('roof_')]
        roof_area = sum(float(np.maximum(np.cross(v[:, 1]-v[:, 0],
                                                  v[:, 2]-v[:, 0])[:, 1], 0).sum()/2)
                        for v in roofs)
        self.assertLess(roof_area, 5000)
        self.assertGreater(float(result['wall_0'][:, :, 1].max()), 20)
        self.assertFalse(any(int(k.split('_')[-1]) >= 10 for k in result))
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.isfinite(faces).all())
            areas = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue(np.all(areas > 0))


if __name__ == '__main__':
    unittest.main()

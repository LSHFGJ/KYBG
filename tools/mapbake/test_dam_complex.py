import json
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline.terrain_grid import Field

import dam_complex as dam


def actual_group():
    root = Path('target/atlas-input/deston')
    data = json.loads((root/'prepass.json').read_text())['data']
    models = {}
    with (root/'models.pack').open('rb') as stream:
        for offset, length in data['models']['blocks'].values():
            stream.seek(offset)
            models.update(json.loads(stream.read(length)))
    job = next(j for j in data['jobs'] if j['id'] == '9_18')
    with (root/'jobs.pack').open('rb') as stream:
        stream.seek(job['span'][0])
        raw = json.loads(stream.read(job['span'][1]))
    rows = dict(raw['instances'])
    keys = next(g for g in raw['families'] if '9_18/b/14' in g)
    parts = [instance_record(rows[k], models[rows[k][0]], key=k) for k in keys]
    meta = data['field']
    field = Field(np.load(root/'heights.npy', mmap_mode='r'),
                  np.load(root/'surface.npy', mmap_mode='r'), meta['origin'], meta['step'])
    return parts, field


@unittest.skipUnless(Path('target/atlas-input/deston/prepass.json').exists(), 'offline source missing')
class DamComplexTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts, cls.field = actual_group()

    def test_matching_is_limited_to_reviewed_group(self):
        minimal = [{'name': p['name'], 'transform': p['transform']} for p in self.parts]
        self.assertEqual(139, len(minimal))
        self.assertTrue(dam.matches('deston', minimal))
        self.assertFalse(dam.matches('haven', minimal))
        self.assertFalse(dam.matches('deston', minimal[:-1]))
        altered = [dict(p) for p in minimal]
        altered[0]['name'] = 'unreviewed'
        self.assertFalse(dam.matches('deston', altered))

    def test_real_reconstruction_has_finite_non_degenerate_faces(self):
        old = {'wall_0': np.zeros((1, 3, 3), dtype='<f4')}
        output = dam.build(self.parts, old, self.field)
        self.assertIn('wall_0', output)
        self.assertGreater(sum(len(v) for v in output.values()), 100)
        slabs = [v for name, v in output.items() if name.startswith('slab_')]
        area = sum(float(np.maximum(np.cross(v[:, 1]-v[:, 0],
                                             v[:, 2]-v[:, 0])[:, 1], 0).sum()/2)
                   for v in slabs)
        self.assertLess(area, 90000)
        for faces in output.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.isfinite(faces).all())
            areas = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue(np.all(areas > 0))
        for part in self.parts:
            if part['name'] in dam.DAM:
                component = dam._build_group([part], self.field)
                positions = np.concatenate(list(component.values())).reshape(-1, 3)
                self.assertLessEqual(float(positions[:, 1].max()), part['vertical_bounds_m'][1] + 1)


if __name__ == '__main__':
    unittest.main()

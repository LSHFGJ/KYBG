import json
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline.terrain_grid import Field

import snow_spans as snow

ROOT = Path('target/atlas-input/vikendi')


def read_slice(path, span):
    with path.open('rb') as f:
        f.seek(span[0])
        return json.loads(f.read(span[1]))


def actual():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = {}
    for span in data['models']['blocks'].values():
        models.update(read_slice(ROOT / 'models.pack', span))
    job = next(j for j in data['jobs'] if j['id'] == '7_13')
    raw = read_slice(ROOT / 'jobs.pack', job['span'])
    uid, row = next((uid, row) for uid, row in raw['instances']
                    if models[row[0]]['name'] == snow.NAME)
    selfamily = next(f for f in raw['families'] if uid in f)
    if len(selfamily) != 1:
        raise AssertionError('source group changed')
    part = instance_record(row, models[row[0]], key=uid)
    grid = data['field']
    field = Field(np.load(ROOT / 'heights.npy', mmap_mode='r'),
                  np.load(ROOT / 'surface.npy', mmap_mode='r'), grid['origin'], grid['step'])
    return part, field


class SnowSpansTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / "prepass.json").exists():
            raise unittest.SkipTest("requires the Vikendi checkpoint")
        cls.part, cls.field = actual()
        cls.old = {'wall_0': np.ones((1, 3, 3), dtype='<f4')}

    def test_scoped_matching_rejects_mixed_parts(self):
        p = self.part
        self.assertTrue(snow.matches('vikendi', [p]))
        self.assertFalse(snow.matches('sanhok', [p]))
        self.assertFalse(snow.matches('vikendi', [p, dict(p, name='unrelated')]))
        self.assertFalse(snow.matches('vikendi', [dict(p, transform=[0]*6)]))
        self.assertFalse(snow.matches('vikendi', [dict(p, transform=[1, 0, 0, 1, 0, 0])]))

    def test_real_bridge_deck_joins_approaches_and_is_open(self):
        p, field = self.part, self.field
        mesh = snow.Mesh(p)
        lo = snow._sample(mesh, field, -23, raw=True)
        hi = snow._sample(mesh, field, 23, raw=True)
        self.assertLess(abs(lo - 51.6), .15)
        self.assertLess(abs(hi - 51.48), .15)
        result = snow.build([p], self.old, field)
        deck = result['deck_0']
        self.assertEqual(12, len(deck))
        self.assertLess(abs(float(deck[:, :, 1].max()) - lo), .15)
        self.assertLess(abs(float(deck[:, :, 1].min()) - (hi - snow.DEPTH)), .15)
        self.assertLess(float(result['wall_0'][:, :, 1].max()), 53)
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertGreater(len(faces), 0)
            area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                           faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue(np.all(area > 0))

    def test_ambiguous_approach_rejected(self):
        class BadField:
            def sample(self, east, south, *, raw=False):
                return 100 if raw else 0
        with self.assertRaises(ValueError):
            snow.build([self.part], self.old, BadField())

    def test_mixed_gazebo_bridge_and_floor(self):
        data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
        models = {}
        for span in data['models']['blocks'].values():
            models.update(read_slice(ROOT / 'models.pack', span))
        job = next(j for j in data['jobs'] if j['id'] == '21_27')
        raw = read_slice(ROOT / 'jobs.pack', job['span'])
        rows = dict(raw['instances'])
        family = next(f for f in raw['families'] if '21_27/b/13' in f)
        parts = [instance_record(rows[u], models[rows[u][0]], key=u) for u in family]
        self.assertTrue(snow.matches('vikendi', parts))
        self.assertFalse(snow.matches('vikendi', parts + [self.part]))
        gazebo = rows['21_27/b/6']
        self.assertEqual('SM_VK_Castle_Gazebo', models[gazebo[0]]['name'])
        self.assertAlmostEqual(37.59, gazebo[7], places=2)
        out = snow.build(parts, self.old, self.field)
        deck = out['deck_0']
        self.assertEqual(12, len(deck))
        self.assertAlmostEqual(5548.66, float(deck[:, :, 0].min()), places=2)
        self.assertAlmostEqual(5586.88, float(deck[:, :, 0].max()), places=2)
        top = deck[2:4, :, 1]
        self.assertAlmostEqual(37.59, float(top.min()), places=2)
        self.assertAlmostEqual(38.51, float(top.max()), delta=.05)
        floor = out['wall_0'][-12:]
        self.assertAlmostEqual(27.92, float(floor[:, :, 1].min()), places=2)
        self.assertAlmostEqual(29.92, float(floor[:, :, 1].max()), places=2)
        for faces in out.values():
            area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue(np.all(area > 0))


if __name__ == '__main__':
    unittest.main()

import json
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline.terrain_grid import Field

import short_spans as spans

ROOT = Path('target/atlas-input/vikendi')


def read_slice(path, span):
    with path.open('rb') as stream:
        stream.seek(span[0])
        return json.loads(stream.read(span[1]))


def actual():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = {}
    for span in data['models']['blocks'].values():
        models.update(read_slice(ROOT / 'models.pack', span))
    jobs = [job for job in data['jobs'] if job['id'] == '27_19']
    raw = read_slice(ROOT / 'jobs.pack', jobs[0]['span'])
    parts = []
    for uid, row in raw['instances']:
        if models[row[0]]['name'] == spans.NAME:
            assert [uid] in raw['families']
            parts.append(instance_record(row, models[row[0]], key=uid))
    grid = data['field']
    field = Field(np.load(ROOT / 'heights.npy', mmap_mode='r'),
                  np.load(ROOT / 'surface.npy', mmap_mode='r'), grid['origin'], grid['step'])
    return parts, field


class ShortSpansTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (ROOT / 'prepass.json').exists():
            raise unittest.SkipTest('requires the Vikendi checkpoint')
        cls.parts, cls.field = actual()
        cls.old = {'wall_0': np.ones((1, 3, 3), dtype='<f4')}

    def test_exact_sites_and_unrelated_groups(self):
        self.assertEqual(2, len(self.parts))
        for part in self.parts:
            self.assertTrue(spans.matches('vikendi', [part]))
            self.assertFalse(spans.matches('taego', [part]))
            self.assertFalse(spans.matches('vikendi', [part, part]))
            changed = dict(part, transform=list(part['transform']))
            changed['transform'][4] += .2
            self.assertFalse(spans.matches('vikendi', [changed]))
            self.assertFalse(spans.matches('vikendi', [dict(part, name='unknown')]))

    def test_actual_anchors_opening_and_nondegenerate_faces(self):
        for part in self.parts:
            mesh = spans.Mesh(part)
            expected = []
            for z in (-15., 15.):
                e, _, n = mesh.world([(0, 0, z)])[0]
                expected.append(float(self.field.sample(e, n, raw=True)))
            result = spans.build([part], self.old, self.field)
            self.assertIsNotNone(result)
            deck = result['deck_0']
            for z, height in zip((-15., 15.), expected):
                e, _, n = mesh.world([(0, 0, z)])[0]
                distances = np.linalg.norm(deck[:, :, (0, 2)] - [e, n], axis=2)
                self.assertLess(float(distances.min()), 3.3)
                end = deck[np.any(distances < 3.3, axis=1)]
                self.assertLess(float(np.min(abs(end[:, :, 1]-height))), .16)
            e, _, n = mesh.world([(0, 0, 0)])[0]
            ground = float(self.field.sample(e, n, raw=False))
            self.assertGreater(float(deck[:, :, 1].min()) - ground, 1.7)
            wall = result['wall_0']
            local = (wall[:, :, (0, 2)] - mesh.origin[(0, 2),]) @ np.linalg.inv(mesh.basis[(0, 2), :][:, (0, 2)])
            self.assertGreater(float(np.min(abs(local[:, :, 0]))), 3.)
            for faces in result.values():
                self.assertEqual(np.dtype('<f4'), faces.dtype)
                area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                               faces[:, 2]-faces[:, 0]), axis=1)
                self.assertTrue(np.all(area > 0))

    def test_reject_ambiguous_terrain_and_bounds(self):
        class Bad:
            def sample(self, e, n, raw=False):
                return 40. if raw else 0.
        for part in self.parts:
            self.assertIsNone(spans.build([part], self.old, Bad()))
            self.assertIsNone(spans.build([dict(part, local_bounds_m=[0]*6)], self.old, self.field))
            self.assertIsNone(spans.build([part], {}, self.field))

    def test_each_approach_vertex_meets_road_and_center_seam_is_shared(self):
        for part in self.parts:
            mesh = spans.Mesh(part)
            deck = spans.build([part], self.old, self.field)['deck_0']
            for z in (-15., 15.):
                for x in (-3.25, 0., 3.25):
                    e, _, n = mesh.world([(x, 0., z)])[0]
                    road = float(self.field.sample(e, n, raw=True))
                    distance = np.linalg.norm(deck[:, :, (0, 2)] - [e, n], axis=2)
                    heights = deck[:, :, 1][distance < .01]
                    self.assertGreaterEqual(len(heights), 1)
                    self.assertLess(float(np.min(abs(heights-road))), .01)
                e, _, n = mesh.world([(0., 0., z)])[0]
                distance = np.linalg.norm(deck[:, :, (0, 2)] - [e, n], axis=2)
                self.assertGreaterEqual(int(np.count_nonzero(distance < .01)), 4)

    def test_reject_nonfinite_or_obstructed_center(self):
        for part in self.parts:
            mesh = spans.Mesh(part)
            center = mesh.origin[(0, 2),]
            field = self.field

            class Obstructed:
                def sample(self, e, n, raw=False):
                    if np.linalg.norm(np.array([e, n])-center) < .01:
                        return float('nan')
                    return field.sample(e, n, raw=raw)

            self.assertIsNone(spans.build([part], self.old, Obstructed()))


if __name__ == '__main__':
    unittest.main()

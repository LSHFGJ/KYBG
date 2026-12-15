import copy
import json
from collections import Counter
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from shapely.geometry import Polygon
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.resources import bounds, parse_key
from mesh_io import read_mesh
from rebuild import _faces
import shipyard_quay as quay

ROOT = Path('target/atlas-input/taego')
PREFIX = 'SM_Tiger_Shipyard_Tiger_Dock0'


def load_data():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = {}
    with (ROOT / 'models.pack').open('rb') as stream:
        for offset, length in data['models']['blocks'].values():
            stream.seek(offset)
            models.update(json.loads(stream.read(length)))
    jobs = {}
    with (ROOT / 'jobs.pack').open('rb') as stream:
        for job in data['jobs']:
            if job['id'] not in {'20_4', '20_5', '22_5', '22_6', '23_5', '24_5'}:
                continue
            stream.seek(job['span'][0])
            jobs[job['id']] = json.loads(stream.read(job['span'][1]))
    return data, models, jobs


def groups(models, jobs):
    result = []
    for tile, raw in jobs.items():
        rows = dict(raw['instances'])
        for family in raw['families']:
            names = [models[rows[u][0]]['name'] for u in family]
            if not any(n.startswith(PREFIX) for n in names):
                continue
            parts = [instance_record(rows[u], models[rows[u][0]], key=u) for u in family]
            result.append((tile, family, parts))
    return result


def isolated_old(raw, family, models, *, field):
    rows = dict(raw['instances'])
    selected = {**raw, 'families': [family], 'instances': [(u, rows[u]) for u in family],
                'rock_outlines': []}
    actual = architecture.realize(selected, models, bounds(parse_key('20_5'), field.origin))
    body = architecture.geometry(actual, field)
    group = body['groups'][0]
    return _faces([n for n in body['nodes'] if n['group'] == group['id']], ([group], field))


def ground_at(triangles, x, z):
    plane = triangles[:, :, [0, 2]].astype('f8')
    a = plane[:, 0, :]
    b, c, q = plane[:, 1, :]-a, plane[:, 2, :]-a, np.array([x, z])-a
    cross = lambda u, v: u[:, 0]*v[:, 1]-u[:, 1]*v[:, 0]
    det = cross(b, c)
    valid = np.abs(det) > 1e-9
    u, v = np.zeros(len(det)), np.zeros(len(det))
    u[valid], v[valid] = cross(q, c)[valid]/det[valid], cross(b, q)[valid]/det[valid]
    hits = np.flatnonzero(valid & (u >= 0) & (v >= 0) & (u+v <= 1))
    i = hits[0]
    y = triangles[i, :, 1]
    return float(y[0] + u[i]*(y[1]-y[0]) + v[i]*(y[2]-y[0]))


@unittest.skipUnless((ROOT / 'prepass.json').exists(), 'offline source missing')
class ShipyardQuayTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data, cls.models, cls.jobs = load_data()
        cls.field = packed_map.open_field(ROOT, data['field'])
        cls.groups = groups(cls.models, cls.jobs)
        cls.tile, cls.family, cls.parts = next(g for g in cls.groups if '20_5/b/871' in g[1])
        cls.old = isolated_old(cls.jobs[cls.tile], cls.family, cls.models, field=cls.field)

    def test_source_and_glb_confirm_buried_quay(self):
        self.assertIn('slab_-4', self.old)
        self.assertIn('wall_-4', self.old)
        path = Path('dist/atlas-verified/taego/models/tiles/20_5.glb')
        if not path.exists():
            path = Path('target/atlas-glb/taego/tiles/20_5.glb')
        mesh = read_mesh(path.read_bytes())
        self.assertTrue(np.array_equal(mesh['wall_-4'], self.old['wall_-4']))
        self.assertAlmostEqual(2.15, ground_at(mesh['Ground'], 5147.35, 1337.22), delta=.02)
        self.assertAlmostEqual(-6.56, ground_at(mesh['Ground'], 5336.68, 1326.12), delta=.02)
        self.assertAlmostEqual(3.3, self.field.sample(5147.35, 1337.22, raw=True), delta=.02)
        self.assertAlmostEqual(-11.12, self.parts[0]['sections'][0]['height_m'], delta=.01)

    def test_all_observed_pure_families_and_mixed_exceptions(self):
        pure = [g for g in self.groups if all(p['name'].startswith(PREFIX) for p in g[2])]
        mixed = [g for g in self.groups if g not in pure]
        self.assertEqual(18, len(pure))
        self.assertEqual(3, len(mixed))
        kinds = Counter()
        for tile, family, parts in pure:
            with self.subTest(tile=tile, family=family[0]):
                minimal = [{'name': p['name'], 'transform': p['transform']} for p in parts]
                self.assertTrue(quay.matches('taego', minimal))
                result = quay.build(parts, {'wall_0': np.ones((1, 3, 3))}, self.field)
                self.assertIsNotNone(result)
                self.assertEqual({'deck_0', 'wall_0'}, set(result))
                for name, faces in result.items():
                    self.assertEqual(np.dtype('<f4'), faces.dtype)
                    self.assertTrue(np.isfinite(faces).all())
                    self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                        faces[:, 2]-faces[:, 0]), axis=1) > 1e-6).all())
                    self.assertGreaterEqual(float(faces[:, :, 1].min()), -11.121)
                    self.assertLessEqual(float(faces[:, :, 1].max()), 3.301)
                self.assertAlmostEqual(-11.12, float(result['wall_0'][:, :, 1].min()), delta=.002)
                self.assertAlmostEqual(3.3, float(result['deck_0'][:, :, 1].max()), delta=.002)
                deck = result['deck_0']
                normals = np.cross(deck[:, 1]-deck[:, 0], deck[:, 2]-deck[:, 0])
                expected_area = sum(Polygon(p['outlines'][0]).area for p in parts)
                self.assertAlmostEqual(expected_area, float(np.maximum(normals[:, 1], 0).sum()/2),
                                       delta=.2)
                kinds.update(p['name'][-1] for p in parts)
        self.assertEqual(set('12345'), set(kinds))
        for _, _, parts in mixed:
            self.assertFalse(quay.matches('taego', parts))

    def test_matches_rejects_unrelated_malformed_and_disconnected(self):
        minimal = [{'name': p['name'], 'transform': p['transform'][:]} for p in self.parts]
        self.assertTrue(quay.matches('taego', minimal))
        self.assertFalse(quay.matches('erangel', minimal))
        changed = copy.deepcopy(minimal)
        changed[0]['name'] = 'SM_Tiger_Dock_Crane_01_Base1'
        self.assertFalse(quay.matches('taego', changed))
        changed = copy.deepcopy(minimal)
        changed[0]['transform'][4] += 50
        self.assertFalse(quay.matches('taego', changed))
        changed = copy.deepcopy(minimal)
        changed[0]['transform'][0] = float('nan')
        self.assertFalse(quay.matches('taego', changed))
        changed = copy.deepcopy(minimal)
        changed[0]['transform'] = changed[1]['transform'][:]
        self.assertFalse(quay.matches('taego', changed))
        changed = copy.deepcopy(minimal)
        changed[0]['transform'][1] = -1
        self.assertFalse(quay.matches('taego', changed))
        self.assertTrue(quay.matches('taego', list(reversed(minimal))))
        shifted = copy.deepcopy(minimal)
        for part in shifted:
            part['transform'][4] += 200
        self.assertTrue(quay.matches('taego', shifted))

    def test_platform_keeps_actual_shapes_and_continuous_body(self):
        result = quay.build(self.parts, self.old, self.field)
        deck, wall = result['deck_0'], result['wall_0']
        np.testing.assert_allclose(deck.min(axis=(0, 1)), [5144.2, 3.08, 1331.22], atol=.002)
        np.testing.assert_allclose(deck.max(axis=(0, 1)), [5150.5, 3.3, 1451.22], atol=.002)
        up = np.cross(deck[:, 1]-deck[:, 0], deck[:, 2]-deck[:, 0])[:, 1]
        self.assertAlmostEqual(756.0, float(np.maximum(up, 0).sum()/2), delta=.1)
        self.assertLess(float(wall[:, :, 1].min()), -11.1)
        self.assertGreater(float(wall[:, :, 1].max()), 3.0)
        changed = copy.deepcopy(self.parts)
        changed[0]['vertical_bounds_m'][1] = float('nan')
        self.assertIsNone(quay.build(changed, self.old, self.field))
        changed = copy.deepcopy(self.parts)
        changed[0]['outlines'][0][0] = (5000, 1300)
        self.assertIsNone(quay.build(changed, self.old, self.field))
        changed = copy.deepcopy(self.parts)
        changed[0]['sections'] = []
        self.assertIsNone(quay.build(changed, self.old, self.field))
        changed = copy.deepcopy(self.parts)
        changed[0]['sections'][0]['height_m'] = float('nan')
        self.assertIsNone(quay.build(changed, self.old, self.field))
        self.assertIsNone(quay.build(self.parts, {}, self.field))

    def test_other_sites_have_ground_below_the_quay(self):
        samples = [('22_5', 5792.01, 1428.71, -2.19),
                   ('22_6', 5801.66, 1632.80, -.52),
                   ('24_5', 6271.08, 1398.04, -1.04)]
        for tile, x, z, expected in samples:
            with self.subTest(tile=tile):
                path = Path('dist/atlas-verified/taego/models/tiles') / (tile + '.glb')
                if not path.exists():
                    path = Path('target/atlas-glb/taego/tiles') / (tile + '.glb')
                height = ground_at(read_mesh(path.read_bytes())['Ground'], x, z)
                self.assertAlmostEqual(expected, height, delta=.04)
                self.assertLess(height, 3.08)
                self.assertGreater(height, -11.12)


if __name__ == '__main__':
    unittest.main()

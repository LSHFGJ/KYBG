import copy
import json
from pathlib import Path
import unittest

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.resources import bounds, parse_key
from rebuild import _faces

import residential_rows as rows

ROOT = Path('target/atlas-input/erangel')


def load_samples():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = {}
    with (ROOT / 'models.pack').open('rb') as stream:
        for offset, length in data['models']['blocks'].values():
            stream.seek(offset)
            models.update(json.loads(stream.read(length)))
    job = next(j for j in data['jobs'] if j['id'] == '21_9')
    with (ROOT / 'jobs.pack').open('rb') as stream:
        stream.seek(job['span'][0])
        raw = json.loads(stream.read(job['span'][1]))
    field = packed_map.open_field(ROOT, data['field'])
    return raw, models, field


def isolate(raw, models, field, *, uid):
    family = next(f for f in raw['families'] if uid in f)
    selected = set(family)
    local = {**raw, 'families': [family], 'rock_outlines': [],
             'instances': [r for r in raw['instances'] if r[0] in selected]}
    data = architecture.realize(local, models, bounds(parse_key('21_9'), field.origin))
    body = architecture.geometry(data, field)
    group = body['groups'][0]
    nodes = [n for n in body['nodes'] if n['group'] == group['id']]
    return group, _faces(nodes, ([group], field))


@unittest.skipUnless((ROOT / 'prepass.json').exists(), 'offline data missing')
class ResidentialRowsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        raw, models, cls.field = load_samples()
        cls.mixed, cls.mixed_old = isolate(raw, models, cls.field, uid='21_9/b/1251')
        cls.row, cls.row_old = isolate(raw, models, cls.field, uid='21_9/b/1256')
        cls.single, cls.single_old = isolate(raw, models, cls.field, uid='21_9/b/1035')
        cls.exception, cls.exception_old = isolate(raw, models, cls.field, uid='21_9/b/2403')

    def test_matching_is_conservative(self):
        for group in (self.mixed, self.row):
            parts = [{k: p[k] for k in ('name', 'transform')} for p in group['parts']]
            self.assertTrue(rows.matches('erangel', parts))
            self.assertFalse(rows.matches('miramar', parts))
            missing_roof = next(i for i, p in enumerate(parts) if p['name'] == rows.ROOF)
            self.assertFalse(rows.matches('erangel', parts[:missing_roof] + parts[missing_roof + 1:]))
            self.assertFalse(rows.matches('erangel', parts + [{'name': 'unknown', 'transform': [1, 0, 0, 1, 0, 0]}]))
        self.assertFalse(rows.matches('erangel', self.single['parts']))

    def test_separate_commercial_roof_is_preserved(self):
        self.assertTrue(rows.matches('erangel', self.exception['parts']))
        self.assertNotIn('roof_0', self.exception_old)
        out = rows.build(self.exception['parts'], self.exception_old, self.field)
        self.assertIsNotNone(out)
        for name, faces in self.exception_old.items():
            np.testing.assert_array_equal(faces, out[name])
        body = next(p for p in self.exception['parts'] if p['name'] == rows.BODY)
        self.check_roof(out['roof_0'], [body])
        self.assertGreater(self.projection(out['roof_0'], body).area, 40)
        single = next(p for p in self.single['parts'] if p['name'] == rows.BODY)
        reference = self.projection(self.single_old['roof_0'], single)
        self.assertLess(reference.difference(self.projection(out['roof_0'], body)).area, 2.5)
        parts = copy.deepcopy(self.exception['parts'])
        for part in parts:
            if part['name'] in rows.COMMERCIAL:
                part['transform'][4] += 2
        self.assertFalse(rows.matches('erangel', parts))

    def test_mixed_recovers_missing_roof_without_changing_other_layers(self):
        self.assertNotIn('roof_0', self.mixed_old)
        out = rows.build(self.mixed['parts'], self.mixed_old, self.field, group=self.mixed)
        self.assertIsNotNone(out)
        for name, faces in self.mixed_old.items():
            np.testing.assert_array_equal(faces, out[name])
        self.check_roof(out['roof_0'], [p for p in self.mixed['parts'] if p['name'] == rows.BODY])

    def test_row_replaces_merged_roof_only(self):
        out = rows.build(self.row['parts'], self.row_old, self.field, group=self.row)
        self.assertIsNotNone(out)
        for name, faces in self.row_old.items():
            if name != 'roof_0':
                np.testing.assert_array_equal(faces, out[name])
        self.check_roof(out['roof_0'], [p for p in self.row['parts'] if p['name'] == rows.BODY])
        self.assertGreater(len(out['roof_0']), len(self.row_old['roof_0']))
        xz = out['roof_0'][:, :, [0, 2]]
        spans = np.linalg.norm(xz[:, :, None, :] - xz[:, None, :, :], axis=-1)
        self.assertLess(spans.max(), 11)

    def test_recovered_roof_projection_matches_independent_house(self):
        single = next(p for p in self.single['parts'] if p['name'] == rows.BODY)
        reference = self.projection(self.single_old['roof_0'], single)
        for group, old in ((self.mixed, self.mixed_old), (self.row, self.row_old)):
            result = rows.build(group['parts'], old, self.field, group=group)
            for body in (p for p in group['parts'] if p['name'] == rows.BODY):
                projected = self.projection(result['roof_0'], body)
                self.assertLess(reference.difference(projected).area, 2.5)

    @staticmethod
    def projection(faces, body):
        local = [np.array([rows._local(body, v[[0, 2]]) for v in face]) for face in faces]
        polygons = [Polygon(face) for face in local]
        return unary_union([p for p in polygons if p.is_valid and p.area > .0001])

    def test_refuses_unexpected_existing_mixed_roof_and_dimensions(self):
        old = dict(self.mixed_old, roof_0=np.ones((1, 3, 3), dtype='<f4'))
        self.assertIsNone(rows.build(self.mixed['parts'], old, self.field, group=self.mixed))
        parts = copy.deepcopy(self.row['parts'])
        next(p for p in parts if p['name'] == rows.BODY)['local_bounds_m'][0] -= 1
        self.assertIsNone(rows.build(parts, self.row_old, self.field, group=self.row))

    def check_roof(self, faces, bodies):
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertTrue(np.isfinite(faces).all())
        self.assertTrue((np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]), axis=1) > 0).all())
        for body in bodies:
            east, south = body['transform'][4:]
            distance = np.linalg.norm(faces[:, :, [0, 2]].mean(axis=1) - [east, south], axis=1)
            self.assertGreater(np.count_nonzero(distance < 5), 0)
        self.assertLessEqual(faces[:, :, 1].max(), max(p['vertical_bounds_m'][1] for p in bodies) + .01)


if __name__ == '__main__':
    unittest.main()

import copy
import json
import unittest
from pathlib import Path

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key

import commercial_roofs as roofs
from mesh_io import read_mesh
from rebuild import _faces

ROOT = Path('target/atlas-input/miramar')
GLB = Path('target/atlas-glb/miramar/tiles/14_11.glb')


def selected_models(instances, index):
    ids = {r[0] for _, r in instances}
    names = {index['ids'][uid] for uid in ids}
    models = {}
    for name in names:
        block = read_slice(ROOT / 'models.pack', index['blocks'][name])
        models.update({k: v for k, v in block.items() if k in ids})
    return models


def isolate(tile, uid, data, *, field):
    job = next(j for j in data['jobs'] if j['id'] == tile)
    raw = read_slice(ROOT / 'jobs.pack', job['span'])
    family = next(g for g in raw['families'] if uid in g)
    instances = [(u, r) for u, r in raw['instances'] if u in family]
    models = selected_models(instances, data['models'])
    local = dict(raw, families=[family], instances=instances, rock_outlines=[])
    realized = architecture.realize(local, models, bounds(parse_key(tile), field.origin))
    geometry = architecture.geometry(realized, field)
    group = geometry['groups'][0]
    nodes = [n for n in geometry['nodes'] if n['group'] == group['id']]
    return group, _faces(nodes, ([group], field))


def plan(faces, body):
    t = np.asarray(body['transform'])
    local = (faces[:, :, [0, 2]] - t[4:]) @ np.linalg.inv(t[:4].reshape(2, 2))
    polygons = [Polygon(face) for face in local]
    return unary_union([p for p in polygons if p.is_valid and p.area > .0001])


@unittest.skipUnless((ROOT / 'prepass.json').exists() and GLB.exists(), 'offline data missing')
class CommercialRoofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
        cls.field = packed_map.open_field(ROOT, data['field'])
        cls.group, cls.old = isolate('14_11', '14_11/b/103', data, field=cls.field)
        cls.single, cls.single_old = isolate('13_29', '13_29/b/147', data, field=cls.field)
        cls.current = read_mesh(GLB.read_bytes())

    def test_recover_source_roof_and_keep_existing_geometry(self):
        parts = self.group['parts']
        self.assertTrue(roofs.matches('miramar', [{k: p[k] for k in ('name', 'transform')} for p in parts]))
        self.assertNotIn('roof_0', self.old)
        body = next(p for p in parts if p['name'] == roofs.BODY)
        center = np.asarray(body['transform'][4:])
        current = self.current['roof_0']
        self.assertFalse(np.any(np.linalg.norm(current[:, :, [0, 2]].mean(axis=1) - center, axis=1) < 12))
        current_high = {face.tobytes() for face in self.current['roof_1']}
        self.assertTrue(all(face.tobytes() in current_high for face in self.old['roof_1']))
        result = roofs.build(parts, self.old, self.field)
        self.assertIsNotNone(result)
        faces = result['roof_0']
        self.assertTrue(np.isfinite(faces).all())
        self.assertTrue((np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0],
                                                 faces[:, 2] - faces[:, 0]), axis=1) > 0).all())
        for key, faces in self.old.items():
            np.testing.assert_array_equal(faces, result[key])
        self.check_roof_plan(parts, body, result)

    def check_roof_plan(self, parts, body, result):
        reference = self.single['parts'][0]
        expected = plan(self.single_old['roof_0'], reference)
        actual = plan(result['roof_0'], body)
        self.assertLess(expected.symmetric_difference(actual).area, .2)
        self.assertGreater(actual.area, 195)
        high = next(p for p in parts if p['name'] == 'City_Residential_06_2S_2F_EXT_new')
        overlap = unary_union([Polygon(r) for r in high['outlines']]).intersection(
            unary_union([Polygon(face[:, (0, 2)]) for face in result['roof_0']]))
        self.assertLess(overlap.area, .05)

    def test_rejects_counterexamples_and_unknown_existing_roof(self):
        parts = self.group['parts']
        self.assertFalse(roofs.matches('erangel', parts))
        self.assertFalse(roofs.matches('miramar', self.single['parts']))
        changed = copy.deepcopy(parts)
        changed[0]['transform'][4] += 2
        self.assertFalse(roofs.matches('miramar', changed))
        self.assertFalse(roofs.matches('miramar', parts[:-1]))
        self.assertIsNone(roofs.build(parts, dict(self.old, roof_0=np.ones((1, 3, 3))), self.field))
        changed = copy.deepcopy(parts)
        next(p for p in changed if p['name'] == roofs.BODY)['local_bounds_m'][0] -= 1
        self.assertIsNone(roofs.build(changed, self.old, self.field))
        changed = copy.deepcopy(parts)
        high = next(p for p in changed if p['name'] == 'City_Residential_06_2S_2F_EXT_new')
        high['outlines'] = next(p for p in changed if p['name'] == roofs.BODY)['outlines']
        self.assertIsNone(roofs.build(changed, self.old, self.field))


if __name__ == '__main__':
    unittest.main()

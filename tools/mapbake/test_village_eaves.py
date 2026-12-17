import copy
import json
from pathlib import Path
import unittest

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key
from rebuild import _faces
import village_eaves as eaves

ROOT = Path('target/atlas-input/miramar')


def sample(uid):
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    tile = uid.split('/')[0]
    job = next(j for j in data['jobs'] if j['id'] == tile)
    raw = packed_map.read_job(ROOT, job['span'])
    family = next(f for f in raw['families'] if uid in f)
    instances = [r for r in raw['instances'] if r[0] in family]
    models = {}
    for _, row in instances:
        block = data['models']['ids'][row[0]]
        models.update(read_slice(ROOT / 'models.pack', data['models']['blocks'][block]))
    field = packed_map.open_field(ROOT, data['field'])
    local = {**raw, 'families': [family], 'rock_outlines': [], 'instances': instances}
    realized = architecture.realize(local, models, bounds(parse_key(tile), field.origin))
    body = architecture.geometry(realized, field)
    group = body['groups'][0]
    old = _faces(body['nodes'], ([group], field))
    return group['parts'], old, field


@unittest.skipUnless((ROOT / 'prepass.json').exists(), 'offline data missing')
class VillageEavesTest(unittest.TestCase):
    def check_roof(self, parts, old, out):
        for name in old:
            if not name.startswith('roof_'):
                np.testing.assert_array_equal(old[name], out[name])
        roofname = next(k for k in old if k.startswith('roof_'))
        house = next(p for p in parts if p['name'] == eaves.HOUSE)
        roof = out[roofname]
        self.assertGreater(len(roof), len(old[roofname]))
        self.assertGreater(float(roof[:, :, 1].min()), house['origin_height_m'] + 2)
        self.assertAlmostEqual(house['origin_height_m'] + 7.73,
                               float(roof[:, :, 1].max()), delta=.04)
        transform = np.asarray(house['transform'])
        local = (roof[:, :, [0, 2]] - transform[4:]) @ np.linalg.inv(
            transform[:4].reshape(2, 2))
        top = np.min(roof[:, :, 1], axis=1) > house['origin_height_m'] + 7.3
        projected = unary_union([Polygon(tri) for tri in local[top]])
        for point in ((0, 0), (-3, -2), (3, -2), (-3, 2), (3, 2)):
            self.assertTrue(projected.covers(Point(point)), point)

    def check_counterexamples(self, parts, old, field):
        roofname = next(k for k in old if k.startswith('roof_'))
        bad = copy.deepcopy(old)
        bad[roofname] = np.zeros((6, 3, 3), dtype='<f4')
        self.assertIsNone(eaves.build(parts, bad, field))
        changed = copy.deepcopy(parts)
        next(p for p in changed if p['name'] == eaves.HOUSE)['transform'][4] += .1
        self.assertFalse(eaves.matches('miramar', changed))
        self.assertFalse(eaves.matches('miramar', parts[:1]))
        changed = copy.deepcopy(parts)
        next(p for p in changed if p['name'] == eaves.CANOPY)['transform'][4] += .1
        self.assertFalse(eaves.matches('miramar', changed))

    def test_known_corruption_and_nearby_counterexamples(self):
        for uid in eaves.SITES:
            with self.subTest(uid=uid):
                parts, old, field = sample(uid)
                self.assertTrue(eaves.matches('miramar', parts))
                self.assertFalse(eaves.matches('erangel', parts))
                out = eaves.build(parts, old, field)
                self.assertIsNotNone(out)
                self.check_roof(parts, old, out)
                self.check_counterexamples(parts, old, field)


if __name__ == '__main__':
    unittest.main()

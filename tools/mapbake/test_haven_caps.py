import json
from pathlib import Path
import unittest

import numpy as np
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.resources import bounds, parse_key

import haven_caps as caps
from rebuild import _faces
from survey import heights

ROOT = Path('target/atlas-input/haven')
SAMPLES = (('2_1', '2_1/b/711'), ('2_1', '2_1/b/2'),
           ('1_1', '1_1/b/9'), ('1_3', '1_3/b/1'),
           ('1_3', '1_3/b/27'), ('2_0', '2_0/b/546'))


def load_models(data):
    models = {}
    with (ROOT / 'models.pack').open('rb') as stream:
        for offset, length in data['models']['blocks'].values():
            stream.seek(offset)
            models.update(json.loads(stream.read(length)))
    return models


def samples():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = load_models(data)
    field = packed_map.open_field(ROOT, data['field'])
    with (ROOT / 'jobs.pack').open('rb') as stream:
        for tile, uid in SAMPLES:
            job = next(j for j in data['jobs'] if j['id'] == tile)
            stream.seek(job['span'][0])
            raw = json.loads(stream.read(job['span'][1]))
            family = next(f for f in raw['families'] if uid in f)
            selected = set(family)
            local = {**raw, 'families': [family], 'rock_outlines': [],
                     'instances': [r for r in raw['instances'] if r[0] in selected]}
            scene = architecture.realize(local, models, bounds(parse_key(tile), field.origin))
            body = architecture.geometry(scene, field)
            group = body['groups'][0]
            nodes = [n for n in body['nodes'] if n['group'] == group['id']]
            yield group['parts'], _faces(nodes, ([group], field)), field


@unittest.skipUnless((ROOT / 'prepass.json').is_file(), 'offline source missing')
class HavenCapsTest(unittest.TestCase):
    def test_six_real_families_remove_only_invented_beam_plates(self):
        count = 0
        for parts, old, field in samples():
            count += 1
            self.assertTrue(caps.matches('haven', parts))
            body = next(p for p in parts if p['name'] == caps.BODY)
            beams = next(p for p in parts if p['name'] == caps.BEAMS)
            origin = body['origin_height_m']
            self.assertEqual([1.1, 4.6, 7.8],
                             [round(s['height_m'] - origin, 2) for s in body['sections']])
            self.assertEqual([1.1, 8.0, 9.9, 12.85],
                             [round(s['height_m'] - origin, 2) for s in beams['sections']])
            result = caps.build(parts, old, field)
            self.assertIsNotNone(result)
            self.assertEqual({'slab_3', 'slab_4'}, old.keys() - result.keys())
            for key in result:
                np.testing.assert_array_equal(old[key], result[key])
            for key, height in caps.LEVELS.items():
                self.assertAlmostEqual(origin + height, float(old[key][:, :, 1].max()), delta=.04)
                faces = old[key]
                horizontal = faces[np.ptp(faces[:, :, 1], axis=1) < .01]
                probe = horizontal[0, :, (0, 2)].mean(axis=1)[None, :]
                self.assertTrue(np.isfinite(heights(faces, probe)[0]))
                self.assertNotIn(key, result)
            self.assertTrue({'slab_0', 'slab_1', 'slab_2', 'roof_4'} <= result.keys())
        self.assertEqual(6, count)

    def test_refuses_unknown_or_modified_geometry(self):
        parts, old, field = next(samples())
        self.assertFalse(caps.matches('erangel', parts))
        self.assertFalse(caps.matches('haven', parts[:-1]))
        altered = [dict(p) for p in parts]
        beam = next(p for p in altered if p['name'] == caps.BEAMS)
        beam['transform'] = list(beam['transform'])
        beam['transform'][4] += .1
        self.assertFalse(caps.matches('haven', altered))
        changed = dict(old)
        changed['slab_3'] = old['slab_3'].copy()
        changed['slab_3'][0, 0, 0] += .1
        self.assertIsNone(caps.build(parts, changed, field))
        changed = dict(old)
        changed['slab_4'] = old['slab_4'] + [0, .2, 0]
        self.assertIsNone(caps.build(parts, changed, field))


if __name__ == '__main__':
    unittest.main()

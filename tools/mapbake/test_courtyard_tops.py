import json
import unittest
from pathlib import Path

import numpy as np

import courtyard_tops as tops
from survey import heights


def fixture():
    parts = []
    for name, count in tops.NAMES.items():
        for i in range(count):
            parts.append({'name': name, 'transform': [1, 0, 0, 1, i * 4 if name == tops.LONG else 8, 0],
                          'origin_height_m': 100 if name == tops.LONG else 94,
                          'local_bounds_m': tops.BOUNDS})
    return parts


def sample_models(root, blocks, needed):
    from tiled_pipeline.model_blocks import read_slice
    models = {}
    for span in blocks.values():
        models.update({k: v for k, v in read_slice(root / 'models.pack', span).items() if k in needed})
    return models


def palace_sample():
    from tiled_pipeline import architecture, packed_map
    from tiled_pipeline.resources import bounds, parse_key
    from rebuild import _faces

    root = Path('target/atlas-input/taego')
    data = json.loads((root / 'prepass.json').read_bytes())['data']
    tile = '11_14'
    field = packed_map.open_field(root, data['field'])
    raw = packed_map.read_job(root, next(j['span'] for j in data['jobs'] if j['id'] == tile))
    family = next(f for f in raw['families'] if '11_14/b/102' in f)
    rows = [r for r in raw['instances'] if r[0] in set(family)]
    needed = {r[1][0] for r in rows}
    models = sample_models(root, data['models']['blocks'], needed)
    raw = {**raw, 'families': [family], 'instances': rows, 'rock_outlines': []}
    scene = architecture.realize(raw, models, bounds(parse_key(tile), field.origin))
    body = architecture.geometry(scene, field)
    group, = body['groups']
    old = _faces([n for n in body['nodes'] if n['group'] == group['id']], ([group], field))
    return group, old, field


class CourtyardTopsTest(unittest.TestCase):
    def test_roof_preserves_all_original_faces(self):
        parts = fixture()
        old = {'wall_0': np.array([[[1, 94, 2], [2, 94, 2], [1, 95, 2]]], dtype='<f4'),
               'slab_0': np.array([[[0, 95, 0], [1, 95, 0], [0, 95, 1]]], dtype='<f4')}
        self.assertTrue(tops.matches('taego', parts))
        result = tops.build(parts, old, None)
        for key in old:
            np.testing.assert_array_equal(old[key], result[key])
        roof = result['roof_0']
        np.testing.assert_allclose(heights(roof, np.array([[8, 0], [8, 3.5], [8, 7]])),
                                   [100, 97.84, 95.68], atol=.02)
        self.assertEqual(np.dtype('<f4'), roof.dtype)

    def test_rejects_existing_roof_mixed_and_malformed_layouts(self):
        parts = fixture()
        old = {'wall_0': np.ones((1, 3, 3))}
        self.assertFalse(tops.matches('rondo', parts))
        self.assertIsNone(tops.build(parts, {**old, 'roof_1': old['wall_0']}, None))
        self.assertFalse(tops.matches('taego', parts + [dict(parts[0])]))
        parts[0]['transform'][4] += 1
        self.assertFalse(tops.matches('taego', parts))

    def test_rotated_placement_and_remote_component(self):
        parts = fixture()
        for p in parts:
            x = p['transform'][4]
            p['transform'] = [0, 1, -1, 0, 20, 30 + x]
        old = {'wall_0': np.ones((1, 3, 3))}
        result = tops.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertAlmostEqual(100, heights(result['roof_0'], np.array([[20, 38]]))[0], places=2)
        parts[-1]['transform'][4] += 30
        self.assertFalse(tops.matches('taego', parts))

    @unittest.skipUnless(Path('target/atlas-input/taego/prepass.json').exists(), 'offline data unavailable')
    def test_isolated_palace_sample(self):
        group, old, field = palace_sample()
        self.assertTrue(tops.matches('taego', group['parts']))
        result = tops.build(group['parts'], old, field)
        for key in old:
            np.testing.assert_array_equal(old[key], result[key])
        self.assertAlmostEqual(35.06, float(result['roof_0'][:, :, 1].max()), places=2)
        self.assertAlmostEqual(30.74, float(result['roof_0'][:, :, 1].min()), delta=.11)


if __name__ == '__main__':
    unittest.main()

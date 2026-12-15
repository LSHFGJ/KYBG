import json
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key
from rebuild import _faces
from mesh_io import read_mesh
from alpine_plates import build, matches

ROOT = Path('target/atlas-input/vikendi')


def mixed_house(groups):
    return next((g for g in groups if any(p['name'] == 'SM_VK_HS_Campsite_01' for p in g['parts'])
                 and any(p['name'] == 'SM_VK_Town_Residential_02' for p in g['parts'])), None)


def sample(tile, number):
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    field = packed_map.open_field(ROOT, data['field'])
    raw = packed_map.read_job(ROOT, next(j['span'] for j in data['jobs'] if j['id'] == tile))
    models = {}
    for span in data['models']['blocks'].values():
        models.update(read_slice(ROOT / 'models.pack', span))
    scene = architecture.realize(raw, models, bounds(parse_key(tile), field.origin))
    body = architecture.geometry(scene, field)
    group = next(g for g in body['groups'] if f'{tile}/b/{number}' in g['keys'])
    nodes = [n for n in body['nodes'] if n['group'] == group['id']]
    old = _faces(nodes, ([group], field))
    mixed = mixed_house(body['groups'])
    return group, old, field, mixed


@unittest.skipUnless(ROOT.exists(), 'offline Vikendi sample unavailable')
class AlpinePlatesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.group, cls.old, cls.field, cls.mixed = sample('15_21', 229)

    def test_remove_only_unsupported_chimney_plate(self):
        group, old = self.group, self.old
        minimal = [{k: p[k] for k in ('name', 'transform')} for p in group['parts']]
        self.assertTrue(matches('vikendi', minimal))
        self.assertFalse(matches('erangel', minimal))
        self.assertFalse(matches('vikendi', self.mixed['parts']))
        self.assertAlmostEqual(49.34, float(old['slab_1'][:, :, 1].max()), delta=.02)
        source = Path('target/atlas-glb/vikendi/tiles/15_21.glb')
        actual = read_mesh(source.read_bytes())['slab_1']
        self.assertFalse(Counter(t.tobytes() for t in old['slab_1'])
                         - Counter(t.tobytes() for t in actual))
        self.assertEqual(4, len(group['doors']))
        self.assertTrue(group['details'])
        result = build(group['parts'], old, self.field, group=group)
        self.assertIsNotNone(result)
        self.assertNotIn('slab_1', result)
        self.assertEqual(set(old) - {'slab_1'}, set(result))
        for layer in result:
            np.testing.assert_array_equal(old[layer], result[layer])

    def test_reject_upper_access_and_unrecognized_details(self):
        group, old = self.group, self.old
        for change in (
            {'doors': group['doors'] + [dict(group['doors'][0], height_m=49.34)]},
            {'details': group['details'] + [dict(group['details'][0], vertical_bounds_m=[44, 49.3])]},
            {'details': group['details'] + [dict(group['details'][0], name='unknown')]},
            {'storeys': group['storeys'] + [group['storeys'][-1]]},
        ):
            self.assertIsNone(build(group['parts'], old, self.field, group={**group, **change}))
        self.assertIsNone(build(group['parts'], {**old, 'slab_1': old['slab_0']}, self.field, group=group))

    def test_real_unrecognized_attached_stair_is_excluded(self):
        group, old, field, _ = sample('21_9', 75)
        self.assertTrue(matches('vikendi', group['parts']))
        self.assertTrue(any(p['name'] == 'SM_Baltic_Exterior_Staircase_01' for p in group['details']))
        self.assertIsNone(build(group['parts'], old, field, group=group))

    def test_access_height_boundary(self):
        group, old = self.group, self.old
        for height, allowed in ((48.58, True), (48.59, False), (float('nan'), False)):
            with self.subTest(height=height):
                door = dict(group['doors'][0], height_m=height)
                changed = {**group, 'doors': group['doors'] + [door]}
                result = build(group['parts'], old, self.field, group=changed)
                self.assertEqual(allowed, result is not None)
        incomplete = {key: value for key, value in group.items() if key != 'doors'}
        self.assertIsNone(build(group['parts'], old, self.field, group=incomplete))

    def test_preserve_plate_for_unaligned_sections_or_storeys(self):
        group, old = self.group, self.old
        body = next(p for p in group['parts'] if p['name'] == 'SM_VK_Town_Residential_02')
        altered = dict(body, sections=[])
        parts = [altered if p is body else p for p in group['parts']]
        self.assertIsNone(build(parts, old, self.field, group=group))
        upper = dict(group['storeys'][1], base=49.5)
        changed = {**group, 'storeys': [group['storeys'][0], upper]}
        self.assertIsNone(build(group['parts'], old, self.field, group=changed))
        malformed = {**old, 'slab_1': old['slab_1'][:-1]}
        self.assertIsNone(build(group['parts'], malformed, self.field, group=group))


if __name__ == '__main__':
    unittest.main()

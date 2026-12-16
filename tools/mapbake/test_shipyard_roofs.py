import copy
import json
from pathlib import Path
import unittest

from shapely.geometry import Point

import shipyard_roofs as rule
import ship_platforms as platforms
from test_ship_platforms import fixture, dual_fixture, scaled_dual_fixture

ROOT = Path("target/atlas-input/taego")
TILE = Path("target/atlas-glb/taego/tiles/23_6.glb")
CASES = (('23_6', '23_6/b/598'), ('23_6', '23_6/b/599'),
         ('24_5', '24_5/b/35'), ('24_5', '24_5/b/36'),
         ('22_5', '22_5/b/15'), ('22_6', '22_6/b/167'))


def load_models(data, ids):
    from tiled_pipeline.model_blocks import read_slice

    models = {}
    for block in {data['models']['ids'][i] for i in ids}:
        contents = read_slice(ROOT / 'models.pack', data['models']['blocks'][block])
        models.update({i: contents[i] for i in ids if i in contents})
    return models


def load_family(data, tile, uid):
    from tiled_pipeline import packed_map

    job = next(j for j in data['jobs'] if j['id'] == tile)
    raw = packed_map.read_job(ROOT, job['span'])
    family = next(g for g in raw['families'] if uid in g)
    local = dict(raw, families=[family], rock_outlines=[],
                 instances=[(u, r) for u, r in raw['instances'] if u in family])
    ids = {r[0] for _, r in local['instances']}
    return local, load_models(data, ids)


def realize_family(data, field, tile, *, uid):
    from tiled_pipeline import architecture
    from tiled_pipeline.resources import bounds, parse_key
    from rebuild import _faces

    local, models = load_family(data, tile, uid)
    body = architecture.geometry(architecture.realize(
        local, models, bounds(parse_key(tile), field.origin)), field)
    group = body['groups'][0]
    nodes = [n for n in body['nodes'] if n['group'] == group['id']]
    return group, _faces(nodes, ([group], field))


class LayerAssertions:
    def assert_other_layers_preserved(self, old, result):
        for key in old:
            if key != 'slab_3':
                self.assertIs(old[key], result[key])


class ShipyardRoofsTest(LayerAssertions, unittest.TestCase):
    def test_trim_upper_plate_and_preserve_other_layers(self):
        for make, empty in ((fixture, (6122, 1562)), (dual_fixture, (5924, 1560)),
                            (scaled_dual_fixture, (6235, 1500))):
            with self.subTest(case=make.__name__):
                parts, old = make()
                self.assertTrue(rule.matches('taego', [dict(name=p['name'], transform=p['transform']) for p in parts]))
                result = rule.build(parts, old, None)
                self.assertIsNotNone(result)
                self.assert_other_layers_preserved(old, result)
                ship = next(p for p in parts if p['name'] == platforms.SHIP21)
                x, z = ship['transform'][4:]
                top = result['slab_3'][:, :, 1].max()
                shape = platforms._top_shape(result['slab_3'], top)
                self.assertTrue(shape.covers(Point(x, z)))
                self.assertFalse(shape.covers(Point(*empty)))
                self.assertAlmostEqual(178.84, shape.area, delta=.6)
                self.assertLess(shape.area, platforms._top_shape(old['slab_3'], top).area / 5)

    def test_reject_wrong_family_and_changed_plate(self):
        parts, old = fixture()
        self.assertFalse(rule.matches('erangel', parts))
        moved = copy.deepcopy(parts)
        moved[0]['transform'][4] += 1
        self.assertFalse(rule.matches('taego', moved))
        old['slab_3'] = old['slab_3'][:-1]
        self.assertIsNone(rule.build(parts, old, None))


@unittest.skipUnless((ROOT / 'prepass.json').exists() and TILE.exists(), 'offline data missing')
class RealShipyardRoofsTest(LayerAssertions, unittest.TestCase):
    def test_source_sections_and_current_glb(self):
        from tiled_pipeline import packed_map
        from mesh_io import read_mesh

        data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
        field = packed_map.open_field(ROOT, data['field'])
        group, old = realize_family(data, field, '23_6', uid='23_6/b/599')
        hall = next(p for p in group['parts'] if p['name'] == platforms.HALL)
        ship = next(p for p in group['parts'] if p['name'] == platforms.SHIP21)
        self.assertEqual([2.82], [round(s['height_m'], 2) for s in hall['sections']])
        self.assertIn(14.22, [round(s['height_m'], 2) for s in ship['sections']])
        center, vessel = Point(6122, 1562), Point(6122, 1574)
        current = read_mesh(TILE.read_bytes())['slab_3']
        self.assertTrue(platforms._top_shape(current, 14.22).covers(center))
        result = rule.build(group['parts'], old, field)
        self.assertIsNotNone(result)
        shape = platforms._top_shape(result['slab_3'], 14.22)
        self.assertFalse(shape.covers(center))
        self.assertTrue(shape.covers(vessel))
        self.assert_other_layers_preserved(old, result)

    def test_six_families_preserve_existing_platforms(self):
        from tiled_pipeline import packed_map

        data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
        field = packed_map.open_field(ROOT, data['field'])
        for tile, uid in CASES:
            with self.subTest(uid=uid):
                group, old = realize_family(data, field, tile, uid=uid)
                parts = group['parts']
                lower = platforms.build(parts, old, field)
                self.assertIsNotNone(lower)
                result = rule.build(parts, lower, field)
                self.assertIsNotNone(result)
                self.assert_other_layers_preserved(lower, result)
                ship = next(p for p in parts if p['name'] == platforms.SHIP21)
                footprint, = platforms._ship_shapes([ship])
                top = result['slab_3'][:, :, 1].max()
                kept = platforms._top_shape(result['slab_3'], top)
                self.assertLess(footprint.difference(kept).area, .6)


if __name__ == '__main__':
    unittest.main()

import json
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from shapely.affinity import affine_transform
from shapely.geometry import MultiPoint, Polygon, box
from shapely.ops import unary_union

from forms import prism
import mine_roofs as roofs


class Field:
    def __init__(self, top):
        self.top = top

    def sample(self, x, z, *, raw):
        return self.top if raw else self.top - 12


def fixture(*, angle=0., base=108.07):
    body = box(-18.17, -12.48, 15.98, 8.66).difference(box(-12, -9, .36, 9))
    upper = box(-18.33, -12.73, 16.13, 6.39).difference(box(-12, -8, -.6, 7))
    tower = box(-40.52, -7.67, -12.71, 7.67).difference(box(-35, -5, -26, 8))
    chimney = box(7.03, -.81, 8.71, .82).difference(box(8.3, 0, 9, 1))
    co, si = np.cos(angle), np.sin(angle)
    transform = [co, si, -si, co, 1000, 1000]
    def world(shape):
        return affine_transform(shape, [co, -si, si, co, 1000, 1000])
    names = ['SilverMBuilding_D_Des', 'SilverMBuilding_D_F01', 'SilverMBuilding_D_F02',
             'SilverMBuilding_D_F03', 'SilverMBuilding_D_Tower', 'SilverM_Chimney_a',
             'SilverM_MetalBeam_a'] + ['SilverM_MetalBeam_b'] * 4
    f01 = body.union(box(-12, -9, -7, 2))
    shapes = [body, f01, body, upper, tower, chimney] + [body] * 5
    heights = [[-4, 12.56], [-4, 12.56], [-4, 12.56], [10.37, 12.77],
               [-7, 20.45], [12.18, 14.57]] + [[0, 3]] * 5
    parts = [dict(key=str(i), name=name, transform=transform[:], origin_height_m=base,
                  vertical_bounds_m=[base + h for h in height],
                  outlines=[list(world(shape).exterior.coords)])
             for i, (name, shape, height) in enumerate(zip(names, shapes, heights))]
    roof = prism(world(body.union(tower).union(box(-11, -8, -7, 2))), bottom=base + 20.15, top=base + 20.47)
    wall = np.array([[[1002, base + 10, 1001], [1002, base + 14, 1001],
                      [1002, base + 14, 1002]]], dtype='<f4')
    return parts, {'roof_5': roof, 'wall_5': wall,
                   'slab_4': prism(world(upper), bottom=base + 10.15, top=base + 10.37)}


def plan(faces, height):
    return unary_union([Polygon(f[:, (0, 2)]) for f in faces
                        if np.all(np.abs(f[:, 1] - height) < .01)])


class MineRoofsTest(unittest.TestCase):
    def test_split_roof_and_keep_other_layers_and_high_features(self):
        for angle, base in ((0., 108.07), (.63, 97.8)):
            parts, old = fixture(angle=angle, base=base)
            result = roofs.build(parts, old, Field(base + 12.73))
            self.assertIsNotNone(result)
            low, high = plan(result['roof_5'], base + 12.73), plan(result['roof_5'], base + 20.47)
            original = plan(old['roof_5'], base + 20.47)
            tower = next(p for p in parts if p['name'] == 'SilverMBuilding_D_Tower')
            chimney = next(p for p in parts if p['name'] == 'SilverM_Chimney_a')
            self.assertGreater(low.area, 250)
            self.assertLess(original.difference(low.union(high).union(Polygon(chimney['outlines'][0]))).area, .25)
            self.assertLess(low.intersection(high).area, .02)
            self.assertLess(original.intersection(Polygon(tower['outlines'][0])).difference(high).area, .02)
            self.assertLess(low.intersection(Polygon(chimney['outlines'][0])).area, .01)
            np.testing.assert_array_equal(old['slab_4'], result['slab_4'])

    def test_high_roof_is_only_tower_and_body_walls_stop_at_roof(self):
        parts, old = fixture()
        old['wall_5'] = np.array([
            [[1005, 118, 1003], [1005, 123, 1003], [1005, 123, 1004]],
            [[969, 118, 1003], [969, 128, 1003], [969, 128, 1004]],
            [[1007, 116, 1003], [1007, 119, 1003], [1007, 119, 1004]],
        ], dtype='<f4')
        result = roofs.build(parts, old, Field(120.8))
        self.assertIsNotNone(result)
        tower = Polygon(next(p for p in parts if p['name'] == roofs.TOWER)['outlines'][0])
        chimney = Polygon(next(p for p in parts if p['name'] == roofs.CHIMNEY)['outlines'][0])
        old_plan = plan(old['roof_5'], 128.54)
        high, low = plan(result['roof_5'], 128.54), plan(result['roof_5'], 120.8)
        self.assertLess(high.difference(tower.buffer(.02)).area, .02)
        self.assertLess(old_plan.difference(tower.union(chimney)).difference(low).area, .25)
        clipped = result['wall_5'][result['wall_5'][:, :, 0].mean(axis=1) > 990]
        self.assertLessEqual(float(clipped[:, :, 1].max()), 120.81)
        for original in old['wall_5'][1:]:
            self.assertTrue(any(np.array_equal(face, original) for face in result['wall_5']))

    def test_reject_mixed_wrong_roof_changed_source_and_bad_dsm(self):
        parts, old = fixture()
        self.assertTrue(roofs.matches('miramar', parts))
        self.assertFalse(roofs.matches('erangel', parts))
        self.assertFalse(roofs.matches('miramar', parts + parts[:1]))
        changed = dict(old, roof_5=old['roof_5'].copy())
        changed['roof_5'][0, 0, 1] += 3
        self.assertIsNone(roofs.build(parts, changed, Field(120.8)))
        duplicate = dict(old, roof_5=np.concatenate((old['roof_5'], old['roof_5'][:1])))
        self.assertIsNone(roofs.build(parts, duplicate, Field(120.8)))
        changed = [dict(p) for p in parts]
        changed[2]['outlines'] = [list(box(990, 990, 991, 991).exterior.coords)]
        self.assertIsNone(roofs.build(changed, old, Field(120.8)))
        self.assertIsNone(roofs.build(parts, old, Field(140)))
        self.assertIsNone(roofs.build(parts, {'roof_5': old['roof_5']}, Field(120.8)))


@unittest.skipUnless(Path('target/atlas-input/miramar/prepass.json').exists() and
                     Path('target/atlas-glb/miramar/tiles/18_14.glb').exists(),
                     'requires the Miramar offline checkpoint and tiles')
class MiramarEvidenceTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tiled_pipeline import packed_map
        root = Path('target/atlas-input/miramar')
        data = json.loads((root / 'prepass.json').read_bytes())['data']
        cls.root, cls.data = root, data
        cls.field = packed_map.open_field(root, data['field'])
        cls.models = {}
        with (root / 'models.pack').open('rb') as stream:
            for offset, length in data['models']['blocks'].values():
                stream.seek(offset)
                cls.models.update(json.loads(stream.read(length)))

    def isolate(self, tile, uid):
        from tiled_pipeline import architecture, packed_map
        from tiled_pipeline.resources import bounds, parse_key
        from rebuild import _faces
        tile_path = Path('target/atlas-glb/miramar/tiles') / (tile + '.glb')
        if not tile_path.exists():
            self.skipTest('offline tile unavailable')
        job = next(j for j in self.data['jobs'] if j['id'] == tile)
        raw = packed_map.read_job(self.root, job['span'])
        family = next(f for f in raw['families'] if uid in f)
        keep = set(family)
        data = {**raw, 'families': [family], 'rock_outlines': [],
                'instances': [r for r in raw['instances'] if r[0] in keep]}
        actual = architecture.realize(data, self.models, bounds(parse_key(tile), self.field.origin))
        body = architecture.geometry(actual, self.field)
        group = body['groups'][0]
        old = _faces([n for n in body['nodes'] if n['group'] == group['id']],
                     ([group], self.field))
        return group['parts'], old

    def assert_in_tile(self, tile, old):
        from mesh_io import read_mesh
        path = Path('target/atlas-glb/miramar/tiles') / (tile + '.glb')
        mesh = read_mesh(path.read_bytes())
        for key in (k for k in old if k.startswith(('roof_', 'wall_'))):
            self.assertFalse(Counter(f.tobytes() for f in old[key]) -
                             Counter(f.tobytes() for f in mesh[key]))

    def assert_wall_layer(self, before, after, *, inner, protected, low):
        counter = Counter(f.tobytes() for f in after)
        for face in before:
            projection = MultiPoint(face[:, (0, 2)]).convex_hull
            if face[:, 1].max() <= low or protected.intersects(projection):
                self.assertGreater(counter[face.tobytes()], 0)
        for face in after:
            if face[:, 1].max() > low + .02:
                self.assertFalse(inner.covers(MultiPoint(face[:, (0, 2)]).convex_hull))

    def assert_wall_preservation(self, old, output, *, original, tower, chimney, low):
        inner = original.buffer(-.15).difference(tower.buffer(.2)).difference(chimney.buffer(.2))
        protected = tower.union(chimney)
        for key in (k for k in old if k.startswith('wall_')):
            self.assert_wall_layer(old[key], output[key], inner=inner,
                                   protected=protected, low=low)
        for key in (k for k in old if k.startswith('slab_')):
            np.testing.assert_array_equal(old[key], output[key])

    def assert_rebuilt_roof(self, parts, old, *, output):
        upper = next(p for p in parts if p['name'] == 'SilverMBuilding_D_F03')
        tower = roofs._shape(next(p for p in parts if p['name'] == roofs.TOWER))
        chimney = roofs._shape(next(p for p in parts if p['name'] == roofs.CHIMNEY))
        tower_part = next(p for p in parts if p['name'] == roofs.TOWER)
        key = self._roof_key(old)
        low = upper['vertical_bounds_m'][1] - .04
        high = tower_part['vertical_bounds_m'][1] + .02
        lower, higher = plan(output[key], low), plan(output[key], high)
        original = plan(old[key], high)
        self.assertEqual('Polygon', lower.geom_type)
        self.assertEqual('Polygon', higher.geom_type)
        self.assertGreater(lower.area, 450)
        self.assertLess(higher.difference(tower.buffer(.02)).area, .03)
        self.assertLess(original.intersection(tower).difference(higher).area, .03)
        self.assertLess(lower.intersection(higher).area, .02)
        self.assertLess(original.difference(lower.union(higher).union(chimney)).area, .25)
        self.assertLess(lower.intersection(chimney.buffer(-.02)).area, .03)
        self.assert_wall_preservation(old, output, original=original, tower=tower,
                                      chimney=chimney, low=low)

    def _roof_key(self, old):
        return next(k for k in old if k.startswith('roof_'))

    def test_three_reviewed_groups(self):
        for tile, uid in [('18_14', '18_14/b/3'), ('20_14', '20_14/b/278'),
                          ('20_14', '20_14/b/279')]:
            with self.subTest(uid=uid):
                parts, old = self.isolate(tile, uid)
                self.assert_in_tile(tile, old)
                output = roofs.build(parts, old, self.field)
                self.assertIsNotNone(output)
                self.assert_rebuilt_roof(parts, old, output=output)

    def test_mixed_group_is_excluded(self):
        for tile, uid in [('19_13', '19_13/b/10'), ('19_16', '19_16/b/11'),
                          ('25_16', '25_16/b/11')]:
            with self.subTest(uid=uid):
                parts, old = self.isolate(tile, uid)
                self.assert_in_tile(tile, old)
                self.assertFalse(roofs.matches('miramar', parts))
                self.assertIsNone(roofs.build(parts, old, self.field))


if __name__ == '__main__':
    unittest.main()

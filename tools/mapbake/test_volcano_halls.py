import unittest
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union
from tiled_pipeline import architecture, checkpoints, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key

from rebuild import _faces
from snapshot import Snapshot, families
import volcano_halls as halls


def slab_area(faces, base):
    t = np.asarray(base['transform'])
    inv = np.linalg.inv(t[:4].reshape(2, 2))
    polygons = []
    for face in faces:
        if np.ptp(face[:, 1]) > .01:
            continue
        xy = (face[:, (0, 2)] - t[4:]) @ inv
        polygon = Polygon(xy)
        if polygon.area > .00001:
            polygons.append(polygon)
    return unary_union(polygons).intersection(box(*halls.INTERIOR[::2], *halls.INTERIOR[1::2])).area


class MixedHallTests(unittest.TestCase):
    def setUp(self):
        self.parts = []
        for name, placements in halls.EXPECTED.items():
            for x, z, sign in placements:
                self.parts.append({'name': name, 'transform': [sign, 0, 0, sign, x, z],
                                   'origin_height_m': 0})

    def test_accepts_only_verified_extras_below_the_slab(self):
        for name, count in halls.EXTRAS.items():
            extra = {'name': name, 'origin_height_m': 3, 'local_bounds_m': [0, 0, 0, 1, 1, 1]}
            mixed = self.parts + [dict(extra) for _ in range(count)]
            self.assertTrue(halls.matches('paramo', mixed))
            mixed[-1]['origin_height_m'] = 4
            self.assertFalse(halls.matches('paramo', mixed))
            mixed[-1]['origin_height_m'] = float('nan')
            self.assertFalse(halls.matches('paramo', mixed))
            self.assertFalse(halls.matches('paramo', self.parts + [{'name': name}]))
            self.assertFalse(halls.matches('paramo', self.parts + [extra] * (count + 1)))
        self.assertFalse(halls.matches('paramo', self.parts + [{'name': 'unknown'}]))

    def test_preserves_other_layers_and_existing_roof(self):
        extra = {'name': 'PF_Chimera_Tarp_Local_Wall_01', 'origin_height_m': 0,
                 'local_bounds_m': [0, 0, 0, 1, 1, 2]}
        inside = [[-10, 4.9, -5], [-11, 4.9, -5], [-10, 4.9, -6]]
        outside = [[1, 4.9, 1], [2, 4.9, 1], [1, 4.9, 2]]
        old = {'slab_1': np.array([inside, outside]), 'wall_0': np.array([inside]),
               'roof_0': np.array([outside])}
        result = halls.build(self.parts + [extra], old, None)
        np.testing.assert_allclose([outside], result['slab_1'])
        np.testing.assert_array_equal(old['wall_0'], result['wall_0'])
        np.testing.assert_array_equal(old['roof_0'], result['roof_0'])


def _tarp_family(raw, models):
    parts = next(p for p, _ in families(raw, models, 'paramo')
                 if len(p) == 55 and any(x['name'] == halls.FLOOR for x in p))
    keys = {p['key'] for p in parts}
    return {**raw, 'instances': [(k, v) for k, v in raw['instances'] if k in keys],
            'families': [sorted(keys)], 'rock_outlines': []}


def _tarp_geometry(root):
    sealed = checkpoints.checked(root / 'prepass.json')
    data = checkpoints.load_prepass(root, sealed['signature'])
    models = {}
    for span in data['models']['blocks'].values():
        models.update(read_slice(root / 'models.pack', span))
    job = next(j for j in data['jobs'] if j['id'] == '2_9')
    raw = _tarp_family(packed_map.read_job(root, job['span']), models)
    field = packed_map.open_field(root, data['field'])
    source = architecture.realize(raw, models, bounds(parse_key('2_9'), field.origin))
    body = architecture.geometry(source, field)
    group = body['groups'][0]
    nodes = [n for n in body['nodes'] if n['group'] == group['id']]
    return group['parts'], _faces(nodes, (body['groups'], field)), field


class MixedHallSourceTests(unittest.TestCase):
    def test_tarp_group_keeps_non_target_geometry(self):
        root = Path('target/atlas-input/paramo')
        if not (root / 'prepass.json').exists():
            self.skipTest('requires the Paramo checkpoint')
        parts, old, field = _tarp_geometry(root)
        self.assertTrue(halls.matches('paramo', parts))
        result = halls.build(parts, old, field)
        base = next(p for p in parts if p['name'] == halls.BODY)
        self.assertGreater(slab_area(old['slab_1'], base), 150)
        self.assertLess(slab_area(result['slab_1'], base), .02)
        for name in old.keys() - {'slab_1', 'roof_0'}:
            np.testing.assert_array_equal(old[name], result[name])
        np.testing.assert_array_equal(old['roof_0'], result['roof_0'][:len(old['roof_0'])])


def _standard_parts(groups):
    return next(g['parts'] for g in groups if len(g['parts']) == 30
                and any(p['name'] == halls.BODY for p in g['parts']))


class ParamoHallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path('target/atlas-input/paramo')
        source = Path('target/atlas-glb/paramo')
        if not root.exists() or not source.exists():
            raise unittest.SkipTest("requires the Paramo checkpoint")
        snapshot = Snapshot(root, source)
        key = '8_4'
        data = architecture.realize(snapshot.jobs[key], snapshot.models,
                                    bounds(parse_key(key), snapshot.field.origin))
        body = architecture.geometry(data, snapshot.field)
        cls.field = snapshot.field
        cls.group = next(g for g in body['groups'] if halls.matches('paramo', g['parts']))
        cls.parts = cls.group['parts']
        cls.standard = _standard_parts(body['groups'])
        nodes = [n for n in body['nodes'] if n['group'] == cls.group['id']]
        cls.old = _faces(nodes, (body['groups'], snapshot.field))

    def test_removes_intruding_slab_but_keeps_other_layers(self):
        base = next(p for p in self.parts if p['name'] == halls.BODY)
        result = halls.build(self.parts, self.old, self.field)
        self.assertGreater(slab_area(self.old['slab_1'], base), 150)
        self.assertLess(slab_area(result['slab_1'], base), .02)
        for name in self.old.keys() - {'slab_1', 'roof_0'}:
            np.testing.assert_array_equal(self.old[name], result[name])
        self.assertGreater(len(result['slab_1']), 0)
        faces = result['slab_1']
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue(np.all(area > 0))

    def test_rejects_other_map_missing_and_moved_parts(self):
        self.assertFalse(halls.matches('sanhok', self.parts))
        self.assertFalse(halls.matches('paramo', self.standard))
        self.assertFalse(halls.matches('paramo', self.parts[:-1]))
        changed = [dict(p) for p in self.parts]
        changed[0]['transform'] = list(changed[0]['transform'])
        changed[0]['transform'][4] += 2
        self.assertFalse(halls.matches('paramo', changed))

    def test_restores_only_missing_source_roof_projection(self):
        wall = next(p for p in self.parts if p['name'] == halls.WALL)
        source = unary_union([Polygon(r) for f in wall['roof_facets'] for r in f['outlines']])
        result = halls.build(self.parts, self.old, self.field)
        previous = self.old['roof_0']
        np.testing.assert_array_equal(previous, result['roof_0'][:len(previous)])
        added = result['roof_0'][len(previous):]
        top = wall['origin_height_m'] + wall['local_bounds_m'][5]
        surface = [Polygon(face[:, (0, 2)]) for face in added
                   if np.allclose(face[:, 1], top, atol=.01)]
        cover = unary_union(surface)
        self.assertGreater(cover.area, 100)
        self.assertLess(cover.difference(source).area, .03)
        self.assertTrue(cover.covers(Point(2118, 1035)))
        existing = unary_union([Polygon(face[:, (0, 2)]) for face in previous
                                if Polygon(face[:, (0, 2)]).area > 1e-5])
        self.assertLess(cover.intersection(existing).area, .03)

    def test_unsafe_roof_projection_keeps_original_roof(self):
        changed = [dict(p) for p in self.parts]
        wall = next(p for p in changed if p['name'] == halls.WALL)
        wall['roof_facets'] = []
        result = halls.build(changed, self.old, self.field)
        np.testing.assert_array_equal(self.old['roof_0'], result['roof_0'])

    def test_preserves_existing_roof_on_another_layer(self):
        existing = np.array([[[2117., -48.4, 1034.], [2119., -48.4, 1034.],
                              [2118., -48.4, 1036.]]], dtype='<f4')
        old = {**self.old, 'roof_3': existing}
        result = halls.build(self.parts, old, self.field)
        np.testing.assert_array_equal(existing, result['roof_3'])
        added = result['roof_0'][len(old['roof_0']):]
        projection = unary_union([Polygon(face[:, (0, 2)]) for face in added
                                  if Polygon(face[:, (0, 2)]).area > 1e-5])
        self.assertLess(projection.intersection(Polygon(existing[0, :, (0, 2)].T)).area, .01)

    def test_rejects_group_with_extra_iron_roofs(self):
        mixed = self.parts + [{'name': 'SM_Chimera_Iron_Roof'}] * 30
        self.assertFalse(halls.matches('paramo', mixed))
        with self.assertRaises(ValueError):
            halls.build(mixed, self.old, self.field)


if __name__ == '__main__':
    unittest.main()

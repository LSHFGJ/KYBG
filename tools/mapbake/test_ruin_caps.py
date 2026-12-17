import json
import unittest
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key

from mesh_io import read_mesh
from rebuild import _faces
import ruin_caps


def top_plan(faces):
    high = faces[:, :, 1].max()
    return unary_union([Polygon(face[:, (0, 2)]) for face in faces
                        if np.all(np.abs(face[:, 1] - high) < .01)])


class RuinCapTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path('target/atlas-input/paramo')
        glb = Path('target/atlas-glb/paramo/tiles/7_7.glb')
        if not (root / 'prepass.json').exists() or not glb.exists():
            raise unittest.SkipTest('requires the Paramo checkpoint and original tile')
        data = json.loads((root / 'prepass.json').read_bytes())['data']
        cls.field = packed_map.open_field(root, data['field'])
        models = {}
        for span in data['models']['blocks'].values():
            models.update(read_slice(root / 'models.pack', span))
        job = next(j for j in data['jobs'] if j['id'] == '7_7')
        raw = packed_map.read_job(root, job['span'])
        cls.raw, cls.models = raw, models
        cls.parts, cls.old = cls.isolate('7_7/b/110')
        cls.other, _ = cls.isolate('7_7/b/109')
        cls.current = read_mesh(glb.read_bytes())

    @classmethod
    def isolate(cls, uid):
        family = next(f for f in cls.raw['families'] if uid in f)
        wanted = set(family)
        data = {**cls.raw, 'families': [family], 'rock_outlines': [],
                'instances': [r for r in cls.raw['instances'] if r[0] in wanted]}
        actual = architecture.realize(data, cls.models,
                                      bounds(parse_key('7_7'), cls.field.origin))
        body = architecture.geometry(actual, cls.field)
        group = body['groups'][0]
        nodes = [n for n in body['nodes'] if n['group'] == group['id']]
        return group['parts'], _faces(nodes, ([group], cls.field))

    def test_trims_unsupported_cap_and_preserves_high_bodies(self):
        self.assertTrue(ruin_caps.matches('paramo', self.parts))
        np.testing.assert_array_equal(self.old['roof_2'], self.current['roof_2'])
        result = ruin_caps.build(self.parts, self.old, self.field)
        self.assertIsNotNone(result)
        old = top_plan(self.old['roof_2'])
        new = top_plan(result['roof_2'])
        self.assertGreater(old.difference(new).area, 250)
        self.assertGreater(new.area, 50)
        self.assertTrue(new.covers(Point(1849, 1845)))
        self.assertTrue(new.covers(Point(1858, 1863.5)))
        self.assertFalse(new.covers(Point(1859.6, 1818.2)))
        for name in self.old.keys() - {'roof_2'}:
            np.testing.assert_array_equal(self.old[name], result[name])
        self.assertGreater(len(result['slab_2']), 0)
        self.assertGreater(len(result['wall_0']), 0)

    def test_rejects_other_map_neighbor_moved_or_mixed_parts(self):
        self.assertFalse(ruin_caps.matches('rondo', self.parts))
        self.assertFalse(ruin_caps.matches('paramo', self.other))
        self.assertFalse(ruin_caps.matches('paramo', self.parts + self.other))
        moved = [dict(p) for p in self.parts]
        moved[0]['transform'] = list(moved[0]['transform'])
        moved[0]['transform'][4] += 100
        self.assertFalse(ruin_caps.matches('paramo', moved))

    def test_rejects_invalid_transforms_and_missing_anchor(self):
        for bad in (None, [1, 0, 0], [float('nan')] * 6, [0, 0, 0, 0, 1840, 1840]):
            parts = [dict(p) for p in self.parts]
            parts[0]['transform'] = bad
            self.assertFalse(ruin_caps.matches('paramo', parts))
        parts = [dict(p) for p in self.parts]
        anchor = next(p for p in parts if p['name'] == 'SM_Chimera_Ruins_corner_01'
                      and abs(p['transform'][4] - 1860.81) < .01)
        anchor['transform'] = list(anchor['transform'])
        anchor['transform'][5] += .5
        self.assertFalse(ruin_caps.matches('paramo', parts))

    def test_retains_high_dsm_and_source_projections(self):
        result = ruin_caps.build(self.parts, self.old, self.field)
        old = top_plan(self.old['roof_2'])
        new = top_plan(result['roof_2'])
        support = ruin_caps._support(self.parts).intersection(old)
        self.assertLess(support.difference(new).area, .1)
        high = []
        for x in range(1827, 1869):
            for z in range(1814, 1867):
                point = Point(x + .5, z + .5)
                if old.covers(point) and self.field.sample(point.x, point.y, raw=True) >= -82.87:
                    high.append(point)
        self.assertGreater(len(high), 100)
        self.assertTrue(all(new.covers(point) for point in high))
        faces = result['roof_2']
        cross = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        self.assertTrue(np.all(np.linalg.norm(cross, axis=1) > 0))
        self.assertEqual(np.dtype('<f4'), faces.dtype)

    def test_refuses_changed_height_or_footprint(self):
        for axis, delta in ((1, 2), (0, 3)):
            altered = {**self.old, 'roof_2': self.old['roof_2'].copy()}
            altered['roof_2'][:, :, axis] += delta
            self.assertIsNone(ruin_caps.build(self.parts, altered, self.field))
        extra = {**self.old, 'roof_2': np.concatenate((self.old['roof_2'], self.old['roof_2'][:1]))}
        self.assertIsNone(ruin_caps.build(self.parts, extra, self.field))

    def test_refuses_changed_source_height_or_dsm(self):
        changed = [dict(p) for p in self.parts]
        anchor = next(p for p in changed if p['name'] == 'SM_Chimera_Ruins_corner_01'
                      and abs(p['transform'][4] - 1860.81) < .01)
        anchor['origin_height_m'] += 3
        self.assertIsNone(ruin_caps.build(changed, self.old, self.field))

        changed = [dict(p) for p in self.parts]
        floor = next(p for p in changed if p['name'] == 'SM_Chimera_Ruins_floor_Small'
                     and abs(p['transform'][4] - 1842.76) < .01)
        floor['local_bounds_m'] = [0, 0, 0, 12, 12, .4]
        self.assertIsNone(ruin_caps.build(changed, self.old, self.field))

        class HighField:
            def sample(self, x, z, *, raw):
                return -82

        self.assertIsNone(ruin_caps.build(self.parts, self.old, HighField()))


if __name__ == '__main__':
    unittest.main()

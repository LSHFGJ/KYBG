import unittest
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union
from tiled_pipeline import architecture
from tiled_pipeline.resources import bounds, parse_key

from rebuild import _faces
from snapshot import Snapshot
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
        cls.standard = next(g['parts'] for g in body['groups'] if len(g['parts']) == 30
                            and any(p['name'] == halls.BODY for p in g['parts']))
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

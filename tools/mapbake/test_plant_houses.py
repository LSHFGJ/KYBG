import unittest
from pathlib import Path

import numpy as np

import plant_houses as houses


def offline(slug):
    return ((Path("target/atlas-input") / slug / "prepass.json").is_file() and
            (Path("target/atlas-glb") / slug / "manifest.json").is_file())


class GreenhouseRules(unittest.TestCase):
    def setUp(self):
        self.a = {'name': houses.TAEGO, 'transform': [1, 0, 0, 1, 100, 200]}
        self.b = {'name': houses.TAEGO, 'transform': [-1, 0, 0, -1, 100, 200]}

    def test_matching_rejects_mixed_and_unrelated_groups(self):
        self.assertTrue(houses.matches('taego', [self.a, self.b]))
        self.assertFalse(houses.matches('vikendi', [self.a, self.b]))
        self.assertFalse(houses.matches('taego', [self.a, self.b, {'name': 'WoodWall_mdl'}]))
        moved = {**self.b, 'transform': [-1, 0, 0, -1, 101, 200]}
        self.assertFalse(houses.matches('taego', [self.a, moved]))

    @unittest.skipUnless(offline("taego"), "requires the Taego checkpoint")
    def test_actual_taego_group_retains_floor_and_trims_roof(self):
        from snapshot import Snapshot
        from rebuild import _faces
        from tiled_pipeline import architecture
        from tiled_pipeline.resources import bounds, parse_key

        snap = Snapshot(Path('target/atlas-input/taego'), Path('target/atlas-glb/taego'))
        key = '13_19'
        data = architecture.realize(snap.jobs[key], snap.models, bounds(parse_key(key), snap.field.origin))
        body = architecture.geometry(data, snap.field)
        group = next(g for g in body['groups'] if houses.matches('taego', g['parts']))
        nodes = [n for n in body['nodes'] if n['group'] == group['id']]
        old = _faces(nodes, (body['groups'], snap.field))
        new = houses.build(group['parts'], old)
        np.testing.assert_array_equal(old['slab_0'], new['slab_0'])
        self.assertGreater(len(new['wall_0']), 0)
        roof = new['roof_0']
        self.assertGreater(np.ptp(roof[:, :, 1]), .9)
        self.assertAlmostEqual(3.47, float(roof[:, :, 1].max()) - group['parts'][0]['origin_height_m'], places=2)
        for layer in new.values():
            self.assertEqual(np.dtype('<f4'), layer.dtype)
            cross = np.cross(layer[:, 1] - layer[:, 0], layer[:, 2] - layer[:, 0])
            self.assertTrue(np.all(np.linalg.norm(cross, axis=1) > 0))

    @unittest.skipUnless(offline("vikendi"), "requires the Vikendi checkpoint")
    def test_vikendi_actual_group(self):
        from snapshot import Snapshot
        from rebuild import _faces
        from tiled_pipeline import architecture
        from tiled_pipeline.resources import bounds, parse_key

        snap = Snapshot(Path('target/atlas-input/vikendi'), Path('target/atlas-glb/vikendi'))
        key = '7_24'
        data = architecture.realize(snap.jobs[key], snap.models, bounds(parse_key(key), snap.field.origin))
        body = architecture.geometry(data, snap.field)
        group = next(g for g in body['groups'] if houses.matches('vikendi', g['parts']))
        old = _faces([n for n in body['nodes'] if n['group'] == group['id']], (body['groups'], snap.field))
        new = houses.build(group['parts'], old)
        for layer in ('slab_0', 'stair_0'):
            np.testing.assert_array_equal(old[layer], new[layer])
        self.assertGreater(np.ptp(new['roof_0'][:, :, 1]), 1.1)
        for layer in new.values():
            cross = np.cross(layer[:, 1] - layer[:, 0], layer[:, 2] - layer[:, 0])
            self.assertTrue(np.all(np.linalg.norm(cross, axis=1) > 0))

    def test_wall_below_eave_keeps_its_area(self):
        from forms import Mesh
        from shapely.geometry import Polygon, box
        from shapely.ops import unary_union

        part = {**self.a, 'origin_height_m': 0}
        mesh = Mesh(part)
        wall = mesh.world([[[-4, 0, 0], [4, 0, 0], [4, 4, 0]],
                           [[-4, 0, 0], [4, 4, 0], [-4, 4, 0]]]).astype('<f4')
        clipped = houses._wall_faces(wall, mesh, 3.46, peak=3.39, drop=1.0)
        def lower_area(triangles):
            shapes = [Polygon(t[:, :2]) for t in triangles]
            return unary_union(shapes).intersection(box(95, 0, 105, 2)).area
        self.assertAlmostEqual(lower_area(wall), lower_area(clipped), places=4)

    @unittest.skipUnless(offline("vikendi") and offline("taego"), "requires both checkpoints")
    def test_actual_tiles_filter_only_new_degenerate_faces(self):
        from snapshot import Snapshot
        from rebuild import _faces
        from tiled_pipeline import architecture
        from tiled_pipeline.resources import bounds, parse_key

        for slug, key in [('taego', '27_12'), ('vikendi', '8_25')]:
            with self.subTest(slug=slug, tile=key):
                snap = Snapshot(Path('target/atlas-input') / slug, Path('target/atlas-glb') / slug)
                data = architecture.realize(snap.jobs[key], snap.models, bounds(parse_key(key), snap.field.origin))
                body = architecture.geometry(data, snap.field)
                groups = [g for g in body['groups'] if houses.matches(slug, g['parts'])]
                self.assertTrue(groups)
                for group in groups:
                    nodes = [n for n in body['nodes'] if n['group'] == group['id']]
                    old = _faces(nodes, ([group], snap.field))
                    self.check_group(group, old)

    def check_group(self, group, old):
        sentinel = np.zeros((1, 3, 3), dtype='<f4')
        old['original_degenerate'] = sentinel
        new = houses.build(group['parts'], old)
        self.assertIs(new['original_degenerate'], sentinel)
        for name in old.keys() - {'wall_0', 'roof_0'}:
            np.testing.assert_array_equal(old[name], new[name])
        for name in ('wall_0', 'roof_0'):
            faces = new[name]
            self.assertGreater(len(faces), 0)
            cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
            self.assertTrue(np.all(np.any(cross != 0, axis=1)))


if __name__ == '__main__':
    unittest.main()

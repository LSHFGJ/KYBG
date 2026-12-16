import copy
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

import baltic_sheds as sheds
from forms import Mesh
from mesh_io import read_mesh
from test_industrial_halls import sample

ROOT = Path('target/atlas-input/erangel')
SAMPLES = [('11_19', 375), ('21_6', 281), ('26_20', 306)]


@unittest.skipUnless((ROOT / 'prepass.json').exists(), 'offline data missing')
class BalticShedsTest(unittest.TestCase):
    def test_surveyed_sheds_and_glb(self):
        for tile, number in SAMPLES:
            with self.subTest(tile=tile):
                self.check_surveyed_shed(tile, number)

    def check_surveyed_shed(self, tile, number):
        group, old, field = sample(tile, number)
        parts = group['parts']
        minimal = [{k: p[k] for k in ('name', 'transform')} for p in parts]
        self.assertTrue(sheds.matches('erangel', minimal))
        self.assertFalse(sheds.matches('miramar', minimal))
        body = next(p for p in parts if p['name'] == sheds.SMALL)
        self.assertEqual(1, len(body['sections']))
        floor = body['sections'][0]['height_m']
        self.assertAlmostEqual(5.45, old['slab_1'][:, :, 1].max() - floor, places=2)
        glb = Path('target/atlas-glb/erangel/tiles') / (tile + '.glb')
        current = read_mesh(glb.read_bytes())
        need = Counter(t.tobytes() for t in old['slab_1'])
        have = Counter(t.tobytes() for t in current['slab_1'])
        self.assertFalse(need - have)
        out = sheds.build(parts, old, field, group=group)
        self.assertIsNotNone(out)
        self.assertNotIn('slab_1', out)
        self.check_preserved_layers(old, out, tile=tile)
        self.check_roof(tile, group, old=old, out=out, current=current)
        self.check_walls(group, old, out)
        self.check_rejections(group, old, field)

    def check_preserved_layers(self, old, out, *, tile):
        for name in out:
            if name == 'roof_0' and name in old:
                if tile != '21_6':
                    np.testing.assert_array_equal(old[name], out[name][:len(old[name])])
            elif name not in ('roof_0', 'wall_1'):
                np.testing.assert_array_equal(old[name], out[name])

    def check_rejections(self, group, old, field):
        parts = group['parts']
        minimal = [{k: p[k] for k in ('name', 'transform')} for p in parts]
        changed = dict(old, slab_1=old['slab_1'].copy())
        changed['slab_1'][0, 0, 0] += .1
        self.assertIsNone(sheds.build(parts, changed, field, group=group))
        self.assertIsNone(sheds.build(parts, old, field, group={**group, 'doors': [{}]}))
        extra = minimal + [{'name': 'unknown', 'transform': [1, 0, 0, 1, 0, 0]}]
        self.assertFalse(sheds.matches('erangel', extra))
        moved = copy.deepcopy(minimal)
        next(p for p in moved if p['name'] == sheds.SMALL)['transform'][4] += 1
        self.assertFalse(sheds.matches('erangel', moved))

    def check_roof(self, tile, group, *, old, out, current):
        body = next(p for p in group['parts'] if p['name'] == sheds.SMALL)
        mesh = Mesh(body)
        coverage = sheds._roof_coverage(out, mesh)
        footprint = box(-15.64, -10.18, 16.76, 10.23)
        self.assertLess(footprint.difference(coverage).area, .03)
        if tile == '26_20':
            self.assertNotIn('roof_1', out)
        if tile == '21_6':
            added = out['roof_0'][:-2]
        else:
            added = out['roof_0'][len(old.get('roof_0', [])):]
        local = (added - mesh.origin) @ np.linalg.inv(mesh.basis)
        polygons = [Polygon(face[:, (0, 2)]) for face in local]
        new = unary_union(polygons)
        self.assertGreater(new.area, 650)
        self.assertLess(new.difference(footprint).area, .03)
        for point in [(-10, -5), (10, 5), (0, 0)]:
            self.assertTrue(new.buffer(.01).covers(Point(point)))
        residual = local[:, :, 1] - (11.11 - .485 * abs(local[:, :, 2]))
        self.assertLess(np.max(abs(residual)), .03)
        if tile == '11_19':
            tile_coverage = sheds._roof_coverage(current, mesh)
            self.assertLess(new.intersection(tile_coverage).area, .03)

    def check_walls(self, group, old, out):
        body = next(p for p in group['parts'] if p['name'] == sheds.SMALL)
        mesh = Mesh(body)
        wall = (out['wall_1'] - mesh.origin) @ np.linalg.inv(mesh.basis)
        slope, peak = sheds._profile(group['parts'], mesh)
        self.assertLess(np.max(wall[:, :, 1] - (peak + slope * abs(wall[:, :, 2]))), .003)
        np.testing.assert_array_equal(old['wall_0'], out['wall_0'])
        old_local = (old['wall_1'] - mesh.origin) @ np.linalg.inv(mesh.basis)
        low = old['wall_1'][(old_local[:, :, 1].max(axis=1) < 6.0)]
        self.assertFalse(Counter(t.tobytes() for t in low) -
                         Counter(t.tobytes() for t in out['wall_1']))

    def test_preserves_unrelated_high_wall_and_rejects_unverified_flat_cap(self):
        group, old, field = sample('26_20', 306)
        body = next(p for p in group['parts'] if p['name'] == sheds.SMALL)
        mesh = Mesh(body)
        neighbor = mesh.world([[25, 15, 0], [26, 15, 0], [25, 16, 0]])[None].astype('<f4')
        extended = {**old, 'wall_1': np.concatenate((old['wall_1'], neighbor))}
        out = sheds.build(group['parts'], extended, field, group=group)
        np.testing.assert_array_equal(neighbor, out['wall_1'][-1:])
        altered = dict(old, roof_1=old['roof_1'].copy())
        altered['roof_1'][0, 0, 1] += .1
        out = sheds.build(group['parts'], altered, field, group=group)
        np.testing.assert_array_equal(altered['roof_1'], out['roof_1'])
        np.testing.assert_array_equal(old['wall_1'], out['wall_1'])

    def test_neighbor_roof_is_not_replaced(self):
        group, old, field = sample('21_6', 281)
        body = next(p for p in group['parts'] if p['name'] == sheds.SMALL)
        mesh = Mesh(body)
        neighbor = mesh.world([[0, 9, 1], [4, 9, 1], [0, 9, 5]])[None].astype('<f4')
        extended = {**old, 'roof_0': np.concatenate((old['roof_0'], neighbor))}
        out = sheds.build(group['parts'], extended, field, group=group)
        np.testing.assert_array_equal(neighbor, out['roof_0'][:1])
        added = out['roof_0'][1:-2]
        local = (added - mesh.origin) @ np.linalg.inv(mesh.basis)
        added_area = unary_union([Polygon(face[:, (0, 2)]) for face in local])
        self.assertLess(added_area.intersection(Polygon([(0, 1), (4, 1), (0, 5)])).area, .01)

    def test_ex_roof_source_and_neighbor_reference(self):
        group, old, field = sample('21_6', 281)
        part = next(p for p in group['parts'] if p['name'] == sheds.EX_ROOF)
        out = sheds.build(group['parts'], old, field, group=group)
        cap = out['roof_0'][-2:]
        self.assertGreaterEqual(cap[:, :, 1].min(), 135.11)
        self.assertLessEqual(cap[:, :, 1].max(), 139.71 + .001)
        projected = unary_union([Polygon(face[:, (0, 2)]) for face in cap])
        source = Polygon(part['roof_facets'][0]['outlines'][0])
        self.assertLess(projected.symmetric_difference(source).area, .01)
        body = next(p for p in group['parts'] if p['name'] == sheds.SMALL)
        mesh = Mesh(body)
        local = (out['roof_0'][:-2] - mesh.origin) @ np.linalg.inv(mesh.basis)
        roof = unary_union([Polygon(face[:, (0, 2)]) for face in local])
        ex_world = np.asarray(part['outlines'][0])
        ex_xyz = np.column_stack((ex_world[:, 0], np.full(len(ex_world), mesh.origin[1]), ex_world[:, 1]))
        ex_local = (ex_xyz - mesh.origin) @ np.linalg.inv(mesh.basis)
        overlap = Polygon(ex_local[:, (0, 2)]).intersection(box(-15.64, -10.18, 16.76, 10.23))
        self.assertLess(overlap.difference(roof).area, .03)
        self.check_reference_roof()

    def check_reference_roof(self):
        group, old, _ = sample('22_13', 6)
        part = next(p for p in group['parts'] if p['key'] == '22_13/b/6')
        mesh = Mesh(part)
        local = (old['roof_0'] - mesh.origin) @ np.linalg.inv(mesh.basis)
        inside = ((local[:, :, 0].min(axis=1) > -3.6) & (local[:, :, 0].max(axis=1) < 3.6)
                  & (local[:, :, 2].min(axis=1) > -2.1) & (local[:, :, 2].max(axis=1) < 2.1))
        reference = old['roof_0'][inside]
        self.assertGreater(len(reference), 0)
        self.assertLessEqual(reference[:, :, 1].max(), part['vertical_bounds_m'][1] + .01)
        glb = Path('target/atlas-glb/erangel/tiles/22_13.glb')
        current = read_mesh(glb.read_bytes())
        self.assertFalse(Counter(t.tobytes() for t in reference) -
                         Counter(t.tobytes() for t in current['roof_0']))

    def test_ex_roof_unexpected_faces_are_not_replaced(self):
        group, old, field = sample('21_6', 281)
        changed = dict(old, roof_0=old['roof_0'].copy())
        changed['roof_0'][0, 0, 1] += .1
        out = sheds.build(group['parts'], changed, field, group=group)
        np.testing.assert_array_equal(changed['roof_0'], out['roof_0'])

    def test_unsupported_sheet_height_does_not_add_roof(self):
        group, old, field = sample('21_6', 281)
        parts = copy.deepcopy(group['parts'])
        next(p for p in parts if p['name'] in sheds.SHEETS)['origin_height_m'] += 2
        out = sheds.build(parts, old, field, group=group)
        np.testing.assert_array_equal(old['roof_0'], out['roof_0'])

    def test_tower_family_is_excluded(self):
        group, old, field = sample('16_6', 159)
        self.assertFalse(sheds.matches('erangel', group['parts']))
        self.assertIsNone(sheds.build(group['parts'], old, field, group=group))


if __name__ == '__main__':
    unittest.main()

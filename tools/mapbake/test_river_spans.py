import unittest
import json
from pathlib import Path
from unittest.mock import patch

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union

import river_spans as bridge


def part(name, transform, height=24.59):
    return dict(name=name, transform=transform, origin_height_m=height,
                local_bounds_m=bridge.BOUNDS[name], outlines=[])


def rondo():
    return [part(bridge.SPAN, [-.882, .471, -.471, -.882, x, z])
            for x, z in [(3005.64, 7338.05), (3040.95, 7319.22),
                         (2970.37, 7356.87), (3076.23, 7300.4)]] + [
        part(bridge.END, [.882, -.471, .471, .882, 3085.04, 7295.7]),
        part(bridge.EDGE, [-.882, .471, -.471, -.882, 3085.04, 7295.7])]


def taego():
    starts = [5356.11, 5396.11, 5436.10, 5476.10, 5518.92, 5558.92,
              5598.91, 5638.91, 5678.88, 5718.88, 5758.87, 5798.87]
    parts = [part(bridge.SPAN, [1, 0, 0, .98, x, 1738.52], 16.07) for x in starts]
    for x, direction in [(5526.08, 1), (5508.93, -1), (5688.89, 1),
                         (5668.89, -1), (5848.85, 1)]:
        parts.append(part(bridge.END, [direction, 0, 0, .98 * direction, x, 1738.52], 16.07))
    for x in (5403.72, 5507.14, 5627.49, 5760.4):
        p = part(bridge.PIER, [1, 0, 0, 1, x, 1738.52], 16.05)
        p['outlines'] = [[(x-2, 1733), (x+2, 1733), (x+2, 1744),
                          (x-2, 1744), (x-2, 1733)]]
        parts.append(p)
    return parts


def top_polygons(triangles, height):
    top = triangles[np.all(np.isclose(triangles[:, :, 1], height, atol=1e-4), axis=1)]
    return [Polygon(t[:, (0, 2)]) for t in top]


def source_parts(tile):
    from engine.normalize import instance_record

    root = Path('target/atlas-input/taego')
    data = json.loads((root / 'prepass.json').read_bytes())['data']

    def read(name, span):
        with (root / name).open('rb') as stream:
            stream.seek(span[0])
            return json.loads(stream.read(span[1]))

    models = {}
    for span in data['models']['blocks'].values():
        models.update(read('models.pack', span))
    job = read('jobs.pack', next(j['span'] for j in data['jobs'] if j['id'] == tile))
    rows = dict(job['instances'])
    return [[instance_record(rows[u], models[rows[u][0]], key=u) for u in family]
            for family in job['families']]


def horizontal_plan(faces, height):
    return unary_union(top_polygons(faces, height))


class RiverSpansTest(unittest.TestCase):
    def test_match_is_map_location_and_component_specific(self):
        parts = rondo()
        brief = [{k: p[k] for k in ('name', 'transform')} for p in parts]
        self.assertTrue(bridge.matches('rondo', brief))
        self.assertFalse(bridge.matches('taego', brief))
        self.assertFalse(bridge.matches('rondo', brief[:-1]))
        brief.append({'name': 'unrelated', 'transform': [1, 0, 0, 1, 0, 0]})
        self.assertFalse(bridge.matches('rondo', brief))

    def test_rondo_output_is_unchanged(self):
        old = {'roof_0': np.ones((1, 3, 3))}
        with patch.object(bridge, '_reviewed_taego', return_value=False):
            before = bridge.build(rondo(), old, None)
        after = bridge.build(rondo(), old, None)
        self.assertEqual(before.keys(), after.keys())
        for layer in before:
            np.testing.assert_array_equal(before[layer], after[layer])

    def test_actual_bridge_decks_join_and_keep_open_sides(self):
        parts = rondo()
        out = bridge.build(parts, {'roof_0': np.ones((1, 3, 3))}, None)
        self.assertEqual(60, len(out['deck_0']))
        self.assertAlmostEqual(24.71, float(out['deck_0'][:, :, 1].max()), places=2)
        self.assertEqual(144, len(out['wall_0']))
        for triangles in out.values():
            self.assertEqual(np.dtype('<f4'), triangles.dtype)
            self.assertTrue(np.isfinite(triangles).all())
            self.assertTrue(np.all(np.linalg.norm(np.cross(triangles[:, 1]-triangles[:, 0],
                                                          triangles[:, 2]-triangles[:, 0]), axis=1) > 1e-5))
        first = parts[0]['transform']
        endpoint = np.array(first[4:]) + 40 * np.array(first[:2])
        self.assertLess(np.linalg.norm(endpoint - np.array(parts[2]['transform'][4:])), .1)

    def test_approach_requires_surface_evidence_between_the_wing_walls(self):
        class Bank:
            def sample(self, x, z, *, raw=False):
                return 24.71 if raw else 24.1

        old = {'roof_0': np.ones((1, 3, 3))}
        result = bridge.build(rondo(), old, Bank())
        deck = result['deck_0']
        end = deck[deck[:, :, 0] > 3120., 1]
        self.assertGreater(len(end), 0)
        self.assertAlmostEqual(24.1, end.max(), delta=.1)
        self.assertAlmostEqual(24.71, deck[:, :, 1].max(), delta=.01)

    def test_taego_spans_and_source_piers(self):
        parts = taego()
        self.assertTrue(bridge.matches('taego', parts))
        result = bridge.build(parts, {'roof_0': np.ones((1, 3, 3))}, None)
        polygons = top_polygons(result['deck_0'], 16.19)
        area = sum(p.area for p in polygons)
        self.assertAlmostEqual(unary_union(polygons).area, area, delta=0.1)
        self.assertAlmostEqual(16.19, float(result['deck_0'][:, :, 1].max()), places=2)
        self.assertAlmostEqual(-2.21, float(result['wall_0'][:, :, 1].min()), places=2)

    def test_duplicate_footprints_merge_and_keep_opening(self):
        from shapely.geometry import box
        shapes = [box(0, 0, 4, 1), box(0, 0, 4, 1), box(0, 2, 4, 3)]
        faces = bridge._merged_prism(shapes, bottom=0, top=1)
        polygons = top_polygons(faces, 1)
        self.assertAlmostEqual(8, sum(p.area for p in polygons))
        self.assertEqual(2, len(unary_union(polygons).geoms))

    def test_changed_family_does_not_use_reviewed_merge(self):
        position, rotation, height, bounds = (taego() for _ in range(4))
        position[1]['transform'][4] += .1
        rotation[1]['transform'][3] = .99
        height[1]['origin_height_m'] += .01
        bounds[1]['local_bounds_m'] = list(bounds[1]['local_bounds_m'])
        bounds[1]['local_bounds_m'][5] += .01
        for parts in (position, rotation, height, bounds):
            with patch.object(
                    bridge, '_taego_geometry', side_effect=AssertionError('unexpected merge')):
                bridge.build(parts, {'roof_0': np.ones((1, 3, 3))}, None)

    def test_west_rondo_family_keeps_wood_and_connects_main_bridge(self):
        locations = [(2793.97, 7450.96), (2723.42, 7488.59), (2688.11, 7507.43),
                     (2652.84, 7526.24), (2758.70, 7469.78), (2864.53, 7413.32),
                     (2899.84, 7394.49), (2829.25, 7432.15)]
        spans = [part(bridge.SPAN, [.882, -.471, .471, .882, x, z]) for x, z in locations]
        wood = {'name': bridge.WOOD, 'transform': [-.627, -.779, .779, -.627, 2878.13, 7411.71]}
        family = [*spans, wood]
        self.assertTrue(bridge.matches('rondo', family))
        marker = np.array([[[2878, 24, 7411], [2879, 24, 7411], [2878, 25, 7411]]], dtype='<f4')
        with patch.object(bridge, '_wood', return_value={'roof_0': marker}) as rebuild:
            out = bridge.build(family, {'wall_0': marker}, object())
        rebuild.assert_called_once()
        np.testing.assert_array_equal(marker, out['roof_0'])
        self.assertEqual(96, len(out['deck_0']))
        final = np.array(locations[6]) + 40 * np.array([.882, -.471])
        prior = rondo()[2]['transform']
        opposing_end = np.array(prior[4:]) + 40 * np.array(prior[:2])
        self.assertLess(np.linalg.norm(final - opposing_end), .1)
        self.assertFalse(bridge.matches('rondo', [*family, {'name': 'unknown', 'transform': [1, 0, 0, 1, 0, 0]}]))

    def test_wood_uses_source_outline_and_vertical_bounds(self):
        wood = dict(name=bridge.WOOD, transform=[1, 0, 0, 1, 2878.13, 7411.71],
                    origin_height_m=24.36, local_bounds_m=[-1.77, -1.56, -.02, 1.77, 1.56, 2.08],
                    outlines=[[(2877, 7411), (2879, 7411), (2879, 7413),
                               (2877, 7413), (2877, 7411)]])
        triangles = bridge._wood(wood, None)['wall_0']
        self.assertAlmostEqual(24.34, float(triangles[:, :, 1].min()), places=2)
        self.assertAlmostEqual(26.44, float(triangles[:, :, 1].max()), places=2)

    def test_single_end_and_two_piece_approach(self):
        end = part(bridge.END, [-.882, .471, -.471, -.882, 2644.02, 7530.95])
        edge = part(bridge.EDGE, [.882, -.471, .471, .882, 2644.02, 7530.95])
        self.assertTrue(bridge.matches('rondo', [end, edge]))
        out = bridge.build([end, edge], {'wall_0': np.ones((1, 3, 3))}, None)
        self.assertEqual(12, len(out['deck_0']))
        west = part(bridge.END, [-1, 0, 0, -.98, 5346.12, 1738.52], 16.07)
        self.assertTrue(bridge.matches('taego', [west]))
        self.assertEqual(12, len(bridge.build([west], {'roof_0': np.ones((1, 3, 3))}, None)['deck_0']))

    def test_reject_unknown_model_dimensions(self):
        parts = rondo()
        parts[0]['local_bounds_m'] = [0, 0, 0, 1, 1, 1]
        with self.assertRaises(ValueError):
            bridge.build(parts, {'roof_0': np.ones((1, 3, 3))}, None)
        with self.assertRaises(ValueError):
            bridge.build(rondo(), {}, None)


class OfflineRiverSpansTest(unittest.TestCase):
    def assert_real_walls(self, parts, outputs):
        before, after = outputs
        old_wall = horizontal_plan(before['wall_0'], 16.19)
        new_wall = horizontal_plan(after['wall_0'], 15.44)
        self.assertLess(old_wall.symmetric_difference(new_wall).area, .1)
        self.assertEqual(2, len(new_wall.geoms))
        self.assertAlmostEqual(new_wall.area, sum(p.area for p in top_polygons(after['wall_0'], 15.44)), delta=.1)
        self.assertAlmostEqual(676.03, new_wall.area, delta=.1)
        piers = [p for p in parts if p['name'] == bridge.PIER]
        self.assertEqual(4, len(piers))
        expected = np.concatenate([bridge._part_layers(p, None)['wall_0'] for p in piers])
        np.testing.assert_array_equal(expected, after['wall_0'][-len(expected):])
        for faces in after.values():
            area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) / 2
            self.assertGreater(float(area.min()), .001)

    def test_real_taego_family_and_current_tile(self):
        from mesh_io import read_mesh

        root = Path('target/atlas-input/taego')
        tile = Path('dist/atlas-verified/taego/models/tiles/21_6.glb')
        if not (root / 'prepass.json').is_file() or not tile.is_file():
            self.skipTest('offline Taego source or verified tile missing')
        families = source_parts('21_6')
        parts = next(p for p in families if bridge.matches('taego', p))
        self.assertTrue(bridge._reviewed_taego(parts))
        old = {'roof_0': np.ones((1, 3, 3))}
        with patch.object(bridge, '_reviewed_taego', return_value=False):
            before = bridge.build(parts, old, None)
        after = bridge.build(parts, old, None)
        original = horizontal_plan(before['deck_0'], 16.19)
        rebuilt = horizontal_plan(after['deck_0'], 16.19)
        tile_faces = read_mesh(tile.read_bytes())['deck_0']
        tile_plan = horizontal_plan(tile_faces, 16.19)
        self.assertLess(original.symmetric_difference(rebuilt).area, .1)
        self.assertLess(original.symmetric_difference(tile_plan).area, .1)
        self.assertEqual('Polygon', rebuilt.geom_type)
        self.assertAlmostEqual(13213.05, rebuilt.area, delta=.1)
        self.assertAlmostEqual(rebuilt.area, sum(p.area for p in top_polygons(after['deck_0'], 16.19)), delta=.1)
        self.assertAlmostEqual(1017.84, sum(p.area for p in top_polygons(before['deck_0'], 16.19)) - original.area, delta=.1)
        self.assert_real_walls(parts, (before, after))

    def test_real_single_end_is_not_the_reviewed_family(self):
        root = Path('target/atlas-input/taego/prepass.json')
        if not root.is_file():
            self.skipTest('offline Taego source missing')
        parts = next(p for p in source_parts('20_6') if len(p) == 1 and bridge.matches('taego', p))
        self.assertAlmostEqual(5346.12, parts[0]['transform'][4], places=2)
        self.assertFalse(bridge._reviewed_taego(parts))
        result = bridge.build(parts, {'roof_0': np.ones((1, 3, 3))}, None)
        self.assertEqual(12, len(result['deck_0']))


if __name__ == '__main__':
    unittest.main()

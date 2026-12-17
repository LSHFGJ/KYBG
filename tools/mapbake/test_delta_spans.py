import unittest

import numpy as np

import delta_spans as bridge


class Field:
    def __init__(self, height):
        self.height = height

    def sample(self, east, south, *, raw=False):
        return self.height if raw else self.height - 5


def part(name, transform, height, *, bounds):
    return {'name': name, 'transform': transform, 'origin_height_m': height,
            'local_bounds_m': bounds}


class DeltaSpansTest(unittest.TestCase):
    def setUp(self):
        self.transition = part(bridge.TRANSITION, [-.595, -.802, .803, -.596, 5279.43, 3994.9],
                               8.67, bounds=[-0., -8.91, -3.61, 16., 8.91, .29])
        self.norails = part(bridge.NO_RAILS, [1.535, .788, -.77, 1.501, 5366.35, 1059.8],
                            5.98, bounds=[-0., -5.43, -3.61, 16., 5.43, .29])

    def test_pure_transition_only(self):
        brief = [{k: self.transition[k] for k in ('name', 'transform')}]
        self.assertTrue(bridge.matches('deston', brief))
        self.assertFalse(bridge.matches('rondo', brief))
        self.assertFalse(bridge.matches('deston', brief + [{'name': 'SM_SandbagWall_02', 'transform': [1, 0, 0, 1, 0, 0]}]))
        self.assertFalse(bridge.matches('deston', [{'name': bridge.TRANSITION, 'transform': [0, 0, 0, 0, 0, 0]}]))

    def test_transition_is_thin_tapered_deck_at_source_height(self):
        result = bridge.build([self.transition], {'wall_0': np.ones((1, 3, 3))}, Field(9.0))
        triangles = result['deck_0']
        self.assertAlmostEqual(8.96, triangles[:, :, 1].max(), places=2)
        self.assertGreater(triangles[:, :, 1].min(), 8.5)
        self.assertEqual(np.dtype('<f4'), triangles.dtype)
        self.assertTrue(np.all(np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0], triangles[:, 2] - triangles[:, 0]), axis=1) > 1e-5))
        self.assertIsNone(bridge.build([self.transition], {'wall_0': np.ones((1, 3, 3))}, Field(20)))

    def test_missing_bridge_restores_deck_without_walls(self):
        result = bridge.restore(self.norails, {}, Field(6.3))
        self.assertEqual({'deck_0'}, set(result))
        triangles = result['deck_0']
        self.assertAlmostEqual(6.27, triangles[:, :, 1].max(), places=2)
        self.assertGreater(triangles[:, :, 1].min(), 5.8)
        self.assertIsNone(bridge.restore(self.norails, result, Field(6.3)))
        self.assertIsNone(bridge.restore(self.norails, {}, Field(12)))

    def test_unconnected_transition_requires_entrance_evidence(self):
        p = part(bridge.TRANSITION, [-.998, .049, -.049, -.999, 5419.62, 5387.62],
                 14.03, bounds=bridge.TRANSITION_BOUNDS)

        class Drop:
            def sample(self, east, south, *, raw=False):
                return 11.64 if abs(east - 5419.62) < .1 else 14.3

        self.assertIsNone(bridge.build([p], {'wall_0': np.ones((1, 3, 3))}, Drop()))
        self.assertIsNotNone(bridge.build([p], {'wall_0': np.ones((1, 3, 3))}, Field(14.3)))

    def test_reject_changed_dimensions_and_missing_field(self):
        self.transition['local_bounds_m'] = [0, 0, 0, 1, 1, 1]
        self.assertIsNone(bridge.build([self.transition], {'wall_0': np.ones((1, 3, 3))}, Field(9)))
        self.assertIsNone(bridge.restore(self.norails, {}, None))

    def test_adjacent_spans_survive_sequential_bake(self):
        from itertools import permutations
        from shapely.geometry import Point, Polygon
        from shapely.ops import unary_union

        parts = [part(bridge.NO_RAILS, t, 5.98, bounds=bridge.NO_RAILS_BOUNDS)
                 for t in ([1.484, .804, -.804, 1.484, 5342.86, 1047.05],
                           [1.535, .788, -.77, 1.501, 5366.35, 1059.8],
                           [1.507, .76, -.76, 1.507, 5390.87, 1072.36])]
        for order in permutations(parts):
            layers = {}
            for item in order:
                new = bridge.restore(item, layers, Field(6.3))
                self.assertIsNotNone(new)
                layers['deck_0'] = np.concatenate([layers.get('deck_0', np.empty((0, 3, 3))), new['deck_0']])
            faces = layers['deck_0']
            top = faces[np.all(np.isclose(faces[:, :, 1], 6.27, atol=.001), axis=1)]
            polygons = [Polygon(face[:, (0, 2)]) for face in top]
            plan = unary_union(polygons)
            self.assertAlmostEqual(sum(p.area for p in polygons), plan.area, delta=.05)
            for item in parts:
                east, _, south = bridge.Mesh(item).world([(8, 0, 0)])[0]
                self.assertTrue(plan.covers(Point(east, south)))

    def test_terrain_and_unrelated_object_do_not_get_overwritten(self):
        mesh = bridge.Mesh(self.norails)
        ground = mesh.world([(0, .6, -5.43), (2, -.1, -5.43), (0, -.1, -3)])
        layers = {'Ground': ground[None].astype('<f4')}
        result = bridge.restore(self.norails, layers, Field(6.3))
        self.assertIsNotNone(result)
        self.assertTrue(np.array_equal(ground.astype('<f4'), layers['Ground'][0]))
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        clipped = bridge._above(ground - mesh.origin, .28)
        obstacle = Polygon(clipped[:, (0, 2)])
        top = result['deck_0'][np.all(np.isclose(result['deck_0'][:, :, 1], 6.27, atol=.001), axis=1)]
        road = unary_union([Polygon((face - mesh.origin)[:, (0, 2)]) for face in top])
        self.assertLess(road.intersection(obstacle).area, .001)
        foreign = mesh.world([(5, .29, -2), (10, .29, -2), (5, .29, 2)])
        self.assertIsNone(bridge.restore(self.norails, {'roof_0': foreign[None]}, Field(6.3)))

class OffsetSpansTest(unittest.TestCase):
    def test_offset_outline_remains_open_and_checks_placement(self):
        name = bridge.OFFSET_LEFT
        part = {'name': name, 'transform': [-.073, .997, -.997, -.073, 7182.54, 4950.45],
                'origin_height_m': 29.25, 'local_bounds_m': bridge.OFFSET_BOUNDS[name]}
        mesh = bridge.Mesh(part)
        part['outlines'] = [[tuple(p[[0, 2]]) for p in mesh.world([(x, 0, z) for x, z in [(-3.64, -5.43), (-3.64, 5.43), (53.13, 5.43), (53.14, -4.09), (53.13, -5.43), (49.94, -5.43), (46.74, -6.03), (4.5, -16.38), (0., -17.05), (-.03, -15.72), (-.02, -6.19), (0., -5.81), (-.05, -5.39)]])]]
        out = bridge.restore(part, {}, Field(29.5))
        self.assertIsNotNone(out)
        self.assertAlmostEqual(29.54, out['deck_0'][:, :, 1].max(), places=2)
        self.assertGreater(out['deck_0'][:, :, 1].min(), 29.2)
        self.assertIsNone(bridge.restore(part, out, Field(29.5)))
        self.assertIsNone(bridge.restore(part, {}, Field(40.)))
        part['transform'][-1] += 50
        self.assertIsNone(bridge.restore(part, {}, Field(29.5)))

    def test_offset_clips_existing_coplanar_deck_and_rejects_roof(self):
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        name = bridge.OFFSET_LEFT
        p = {'name': name, 'transform': [.977, -.215, .215, .977, 6535.88, 5503.93],
             'origin_height_m': 36.21, 'local_bounds_m': bridge.OFFSET_BOUNDS[name]}
        mesh = bridge.Mesh(p)
        local = [(-3.64, -5.43), (-3.64, 5.43), (53.13, 5.43), (53.14, -4.09),
                 (53.13, -5.43), (49.94, -5.43), (46.74, -6.03), (4.5, -16.38),
                 (0., -17.05), (-.03, -15.72), (-.02, -6.19), (0., -5.81), (-.05, -5.39)]
        p['outlines'] = [[tuple(v[[0, 2]]) for v in mesh.world([(x, 0, z) for x, z in local])]]
        existing = mesh.world([(20, .29, -3), (30, .29, -3), (20, .29, 3)])[None].astype('<f4')
        layers = {'deck_0': existing.copy()}
        result = bridge.restore(p, layers, Field(36.5))
        self.assertIsNotNone(result)
        self.assertTrue(np.array_equal(existing, layers['deck_0']))
        top = result['deck_0'][np.all(np.isclose(result['deck_0'][:, :, 1], 36.5, atol=.001), axis=1)]
        road = unary_union([Polygon(face[:, (0, 2)]) for face in top])
        self.assertLess(road.intersection(Polygon(existing[0][:, (0, 2)])).area, .01)
        raised = existing.copy()
        raised[:, :, 1] += .03
        self.assertIsNotNone(bridge.restore(p, {'deck_0': raised}, Field(36.5)))
        raised[:, :, 1] += .15
        self.assertIsNone(bridge.restore(p, {'deck_0': raised}, Field(36.5)))
        overhead = existing.copy()
        overhead[:, :, 1] += 1.86
        self.assertIsNone(bridge.restore(p, {'wall_0': overhead}, Field(36.5)))
        self.assertIsNone(bridge.restore(p, {'roof_0': existing}, Field(36.5)))


if __name__ == '__main__':
    unittest.main()

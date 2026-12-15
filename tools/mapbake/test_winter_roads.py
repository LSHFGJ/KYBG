import unittest
import inspect
import numpy as np
import winter_roads as roads


class Field:
    def __init__(self, height=46.7):
        self.height = height

    def sample(self, east, south, *, raw=False):
        return self.height


class ObstructedField(Field):
    def __init__(self, part):
        self.mesh = roads.Mesh(part)

    def sample(self, east, south, *, raw=False):
        point = np.array([east, 0., south]) - self.mesh.origin
        local = point @ np.linalg.inv(self.mesh.basis)
        if not raw and abs(local[0] - 2.) < .2 and abs(local[2]) < 1.:
            return 49.
        return 46.7


class WinterRoadsTest(unittest.TestCase):
    def part(self):
        return {'name': roads.NAME, 'transform': list(roads.SITES[0]),
                'origin_height_m': 22.44,
                'local_bounds_m': list(roads.BOUNDS)}

    def test_deck_is_open_and_reaches_road(self):
        part = self.part()
        self.assertTrue(roads.matches('vikendi', [part]))
        result = roads.build([part], {'wall_0': np.ones((1, 3, 3))}, Field())
        self.assertIsNotNone(result)
        deck = result['deck_0']
        self.assertEqual(np.dtype('<f4'), deck.dtype)
        self.assertGreater(len(deck), 0)
        self.assertLess(np.max(deck[:, :, 1]), 47.0)
        self.assertTrue(np.all(np.linalg.norm(np.cross(deck[:, 1]-deck[:, 0],
                                                        deck[:, 2]-deck[:, 0]), axis=1) > 0))

    def test_unknown_group_and_unsafe_ground_are_rejected(self):
        part = self.part()
        self.assertFalse(roads.matches('rondo', [part]))
        self.assertFalse(roads.matches('vikendi', [part, part]))
        self.assertIsNone(roads.build([part], {'wall_0': np.ones((1, 3, 3))}, Field(50)))

    def test_two_halves_overlap_at_the_center(self):
        points = []
        for site in roads.SITES:
            part = self.part()
            part['transform'] = list(site)
            mesh = roads.Mesh(part)
            points.append(mesh.world([(0., 0., roads.SEAM)])[0])
        distance = np.linalg.norm(points[0] - points[1])
        self.assertLess(distance, .12)
        self.assertGreater(np.dot(points[1] - points[0],
                                  np.array([-.4739, 0., .8806])), 0.)

    def test_interior_ground_obstruction_is_not_overwritten(self):
        part = self.part()
        old = {'wall_0': np.ones((1, 3, 3))}
        self.assertIsNone(roads.build([part], old, ObstructedField(part)))

    def test_height_api_limits_positional_arguments(self):
        params = inspect.signature(roads._height).parameters.values()
        positional = [p for p in params if p.kind in
                      (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        self.assertLessEqual(len(positional), 3)

    def test_unexpected_original_layer_is_not_discarded(self):
        part = self.part()
        old = {'wall_0': np.ones((1, 3, 3)), 'detail_0': np.ones((1, 3, 3))}
        self.assertIsNone(roads.build([part], old, Field()))


if __name__ == '__main__':
    unittest.main()

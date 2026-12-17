import unittest
import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

import gym_tops as gym


class Field:
    def sample(self, x, z, *, raw=False):
        return np.full_like(x, 18.7 if raw else 6.3, dtype=float)


def fixture():
    ring = [(-18.1, -15.5), (-18.29, -15.5), (-18.29, 15.5),
            (-18.1, 15.5), (-18.1, 15.7), (2.8, 15.7), (2.8, 15.5),
            (2.99, 15.5), (2.99, 2.6), (5.3, 2.58), (5.29, -2.6),
            (2.99, -2.6), (2.99, -15.5), (2.8, -15.5),
            (2.8, -15.7), (-18.1, -15.7), (-18.1, -15.5)]
    parts = []
    for name, count in gym.NAMES.items():
        for _ in range(count):
            h = 18.72 if name.endswith('Tiles_03') else 6.82
            parts.append({'name': name, 'transform': [1, 0, 0, 1, 0, 0],
                          'origin_height_m': h, 'key': 'part', 'model': 'x'})
    body = parts[0]
    body.update(outlines=[ring], local_bounds_m=[-18.29, -15.7, -3, 5.3, 15.7, 11.9])
    walls = []
    for a, b in zip(ring, ring[1:]):
        walls.append([[a[0], 18.72, a[1]], [b[0], 18.72, b[1]], [a[0], 15.52, a[1]]])
    old = {'wall_1': np.asarray(walls, dtype=np.float32),
           'roof_1': np.asarray([[[-4, 18.72, 15.4], [-2, 18.72, 15.4],
                                  [-2, 16.89, 15.7]]], dtype=np.float32),
           'slab_1': np.asarray([[[0, 15.52, 0], [1, 15.52, 0], [0, 15.52, 1]]], dtype=np.float32)}
    return parts, old


class GymTopsTest(unittest.TestCase):
    def test_restores_supported_missing_roof_and_preserves_layers(self):
        parts, old = fixture()
        result = gym.build(parts, old, Field())
        self.assertIsNotNone(result)
        self.assertIs(result['wall_1'], old['wall_1'])
        self.assertIs(result['slab_1'], old['slab_1'])
        np.testing.assert_array_equal(old['roof_1'], result['roof_1'][:1])
        added = result['roof_1'][1:]
        self.assertEqual(np.dtype('float32'), added.dtype)
        normals = np.cross(added[:, 1]-added[:, 0], added[:, 2]-added[:, 0])
        self.assertTrue(np.all(normals[:, 1] > 1e-7))
        self.assertTrue(np.allclose(added[:, :, 1], 18.72))
        plan = unary_union([Polygon(t[:, (0, 2)]) for t in added])
        self.assertGreater(plan.area, 670)
        self.assertTrue(plan.covers(Point(-10, 0)))
        self.assertFalse(plan.intersects(Point(-3, 15.5)))

    def test_complete_roof_unchanged(self):
        parts, old = fixture()
        result = gym.build(parts, old, Field())
        self.assertIsNone(gym.build(parts, result, Field()))

    def test_rotated_translated_template(self):
        parts, old = fixture()
        matrix = np.array([[0, -1], [1, 0]])
        origin = np.array([200., 300.])
        for part in parts:
            part['transform'] = [0, -1, 1, 0, *origin]
        body = parts[0]
        body['outlines'] = [(np.asarray(ring) @ matrix + origin).tolist()
                            for ring in body['outlines']]
        for name, triangles in old.items():
            values = triangles.copy()
            values[:, :, (0, 2)] = values[:, :, (0, 2)] @ matrix + origin
            old[name] = values
        result = gym.build(parts, old, Field())
        self.assertIsNotNone(result)
        self.assertIs(result['wall_1'], old['wall_1'])

    def test_rejects_mixed_parts_bad_support_and_wrong_surface(self):
        parts, old = fixture()
        self.assertFalse(gym.matches('erangel', parts))
        self.assertFalse(gym.matches('rondo', parts + [{'name': 'other'}]))
        self.assertIsNone(gym.build(parts, {**old, 'wall_1': old['wall_1'][:1]}, Field()))
        high = np.asarray([[[0, 20, 0], [1, 20, 0], [0, 19, 1]]], dtype=np.float32)
        self.assertIsNone(gym.build(parts, {**old, 'detail_2': high}, Field()))
        self.assertIsNone(gym.build(parts, {**old, 'roof_0': old['slab_1']}, Field()))
        class WrongField:
            def sample(self, x, z, *, raw=False):
                return np.zeros_like(x)
        self.assertIsNone(gym.build(parts, old, WrongField()))
        parts[0]['local_bounds_m'][0] = -12
        self.assertIsNone(gym.build(parts, old, Field()))


if __name__ == '__main__':
    unittest.main()

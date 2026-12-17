import unittest
from copy import deepcopy

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

import quarry_spans as spans
from test_construction_spans import part
from forms import Mesh


def example():
    parts = []
    for i in range(4):
        e, s = 2976.83 + 3.905 * i, 2059.30 - 17.078 * i
        t = [.195, -.853, .853, .195, e, s]
        parts.append(part(spans.SPAN, t, height=5.14, bounds=spans.BOUNDS[spans.SPAN]))
        if i:
            parts.append(part(spans.PIER, t, height=5.14, bounds=spans.BOUNDS[spans.PIER]))
            floor = [-.688, -.157, .106, -.463, e, s]
            parts.append(part(spans.FLOOR, floor, height=-11.07, bounds=spans.BOUNDS[spans.FLOOR]))
    for i, sign in ((0, 1), (4, -1)):
        e, s = 2976.83 + 3.905 * i, 2059.30 - 17.078 * i
        t = [sign * .195, -sign * .853, .853, .195, e, s]
        parts.append(part(spans.END, t, height=5.14, bounds=spans.BOUNDS[spans.END]))
    return parts


class Field:
    def sample(self, east, south, *, raw=False):
        delta = np.array([east - 2976.83, south - 2059.30])
        x = float(delta @ np.array([.195, -.853]) / (.195**2 + .853**2))
        if x < -10:
            return 5.29 + (-x - 10) * .1
        if x < 0:
            return 5.29 if raw else 4.5
        if x < 80:
            return 6.42 if raw else -6
        if x < 96:
            return 5.29 if raw else 4.6
        return max(4.6, 5.29 - .18 * (x - 96))


def old_layers():
    slab = np.array([[[1, 2, 3], [2, 2, 3], [1, 2, 4]]], dtype='<f4')
    roof = np.repeat(slab.copy(), 6, axis=0)
    roof[:, 0, 1] = -13.12
    roof[:, 1:, 1] = 6.42
    return {'roof_0': roof, 'wall_0': slab.copy(), 'slab_-1': slab.copy(), 'stair_1': slab.copy()}


class QuarrySpansTest(unittest.TestCase):
    def test_each_landing_is_one_consistently_wound_strip(self):
        for part_record in [p for p in example() if p['name'] == spans.END]:
            layers = {'deck_0': []}
            mesh = Mesh(part_record)
            spans._landing(mesh, Field(), layers)
            faces, = layers['deck_0']
            _, ids = np.unique(faces.reshape(-1, 3), axis=0, return_inverse=True)
            triangles = ids.reshape(-1, 3)
            directed = triangles[:, ((0, 1), (1, 2), (2, 0))].reshape(-1, 2)
            _, counts = np.unique(np.sort(directed, axis=1), axis=0, return_counts=True)
            self.assertEqual(set(counts), {2})
            self.assertEqual(len(np.unique(directed, axis=0)), len(directed))
            a, b, c = (faces - mesh.origin).transpose(1, 0, 2)
            self.assertGreater(np.einsum('ij,ij->', a, np.cross(b, c)), 0.)

    def test_build_continuous_and_preserve_old_slab(self):
        parts = example()
        slab = np.array([[[1, 2, 3], [2, 2, 3], [1, 2, 4]]], dtype='<f4')
        old = old_layers()
        self.assertTrue(spans.matches('rondo', parts))
        result = spans.build(parts, old, Field())
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(slab, result['slab_-1'])
        np.testing.assert_array_equal(slab, result['stair_1'])
        self.assertIn('wall_0', result)
        deck = result['deck_0']
        coverage = unary_union([Polygon(t[:, (0, 2)]) for t in deck if Polygon(t[:, (0, 2)]).area > 1e-6])
        mesh = Mesh(parts[0])
        for x in np.arange(-15, 96, 1):
            for z in (-4, 0, 4):
                e, _, s = mesh.world([(x, 0, z)])[0]
                self.assertTrue(coverage.covers(Point(e, s)), (x, z))
        for faces in result.values():
            area = np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0]), axis=1)
            self.assertTrue(np.all(area > 1e-5))
            self.assertEqual(np.dtype('<f4'), faces.dtype)

    def test_rejects_mixed_bad_stations_and_unsafe_surface(self):
        parts = example()
        self.assertFalse(spans.matches('taego', parts))
        extra = deepcopy(parts)
        extra.append(deepcopy(extra[0]))
        self.assertFalse(spans.matches('rondo', extra))
        missing_end = deepcopy(parts[:-1])
        self.assertFalse(spans.matches('rondo', missing_end))
        wider = deepcopy(parts)
        wider[0]['transform'][0] *= 1.2
        self.assertFalse(spans.matches('rondo', wider))
        shifted = deepcopy(parts)
        shifted[1]['transform'][4] += 2
        self.assertFalse(spans.matches('rondo', shifted))
        class Missing(Field):
            def sample(self, east, south, *, raw=False):
                return float('nan')
        self.assertIsNone(spans.build(parts, old_layers(), Missing()))
        self.assertIsNone(spans.build(parts, {}, Field()))
        class Gap(Field):
            def sample(self, east, south, *, raw=False):
                x = (np.array([east - 2976.83, south - 2059.30]) @ [.195, -.853]) / (.195**2 + .853**2)
                return 4 if raw and 28 < x < 32 else super().sample(east, south, raw=raw)
        self.assertIsNone(spans.build(parts, old_layers(), Gap()))
        class BadLanding(Field):
            def sample(self, east, south, *, raw=False):
                x = (np.array([east - 2976.83, south - 2059.30]) @ [.195, -.853]) / (.195**2 + .853**2)
                return 1 if x > 97 else super().sample(east, south, raw=raw)
        self.assertIsNone(spans.build(parts, old_layers(), BadLanding()))


if __name__ == '__main__':
    unittest.main()

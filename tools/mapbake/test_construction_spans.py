import unittest
from copy import deepcopy

import numpy as np

import construction_spans as spans
from forms import Mesh
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union


class Field:
    def __init__(self, *, second=False):
        self.anchor = np.array([6903.68, 256.02] if second else [6512.49, 5447.70])
        self.axis = np.array([.998, .071] if second else [-.996, .093])
        self.length = 140.1 if second else 360
        self.height = 15.76 if second else 5.52

    def sample(self, east, south, *, raw=False):
        x = (np.array([east, south]) - self.anchor) @ self.axis
        if raw:
            return self.height + (1.28 if 0 < x < self.length else .15)
        return self.height - .25 if x < -16 or x > self.length + 16 else -17.3


def part(name, transform, *, height, bounds):
    p = dict(name=name, transform=transform, origin_height_m=height,
             local_bounds_m=bounds)
    mesh = Mesh(p)
    l, b, _, r, f, _ = bounds
    p['outlines'] = [[(x, z) for x, _, z in mesh.world(
        [(l, 0, b), (r, 0, b), (r, 0, f), (l, 0, f), (l, 0, b)])]]
    return p


def example():
    result = []
    for i in range(18):
        e, s = 6512.49 - 19.915 * i, 5447.7 + 1.866 * i
        t = [-.996, .093, -.093, -.996, e, s]
        result.append(part(spans.SPAN, t, height=5.52, bounds=spans.BOUNDS[spans.SPAN]))
        if i:
            t = [-.996, .093, -.093, -.996, e + .08, s - .01]
            result.append(part(spans.PIER, t, height=5.52, bounds=spans.BOUNDS[spans.PIER]))
            t = [.075, .803, -.541, .051, e + .06, s - .06]
            result.append(part(spans.FLOOR, t, height=-13.01, bounds=spans.BOUNDS[spans.FLOOR]))
    t = [-.996, .093, -.093, -.996, 6512.49, 5447.7]
    result.append(part(spans.END, t, height=5.52, bounds=spans.BOUNDS[spans.END]))
    return result


def second_example():
    result = []
    for i in range(7):
        e, s = 6903.68 + 19.97 * i, 256.02 + 1.42 * i
        t = [.998, .071, -.071, .998, e, s]
        result.append(part(spans.SPAN, t, height=15.76, bounds=spans.BOUNDS[spans.SPAN]))
        if i:
            result.append(part(spans.PIER, t, height=15.76, bounds=spans.BOUNDS[spans.PIER]))
            floor = [.057, -.805, .542, .039, e - .04, s + .05]
            result.append(part(spans.FLOOR, floor, height=-2.76, bounds=spans.BOUNDS[spans.FLOOR]))
    result.append(part(spans.END, [.998, .071, -.071, .998, 6903.68, 256.02],
                       height=15.76, bounds=spans.BOUNDS[spans.END]))
    result.append(part(spans.END, [-.998, -.071, -.071, .998, 7043.49, 265.97],
                       height=15.76, bounds=spans.BOUNDS[spans.END]))
    return result


def third_example():
    result = []
    for i in range(4):
        east, south = 4599.80 + 1.645 * i, 6361.60 - 19.95 * i
        t = [.082, -.997, .877, .072, east, south]
        result.append(part(spans.SPAN, t, height=57.12, bounds=spans.BOUNDS[spans.SPAN]))
        if i:
            result.append(part(spans.PIER, t, height=57.12, bounds=spans.BOUNDS[spans.PIER]))
            floor = [-.804, -.066, .039, -.476, east + .05, south + .05]
            result.append(part(spans.FLOOR, floor, height=38.59, bounds=spans.BOUNDS[spans.FLOOR]))
    result.append(part(spans.END, [.082, -.997, .877, .072, 4599.8, 6361.6],
                       height=57.12, bounds=spans.BOUNDS[spans.END]))
    result.append(part(spans.END, [-.082, .997, .877, .072, 4606.38, 6281.78],
                       height=57.12, bounds=spans.BOUNDS[spans.END]))
    return result


class ThirdField:
    def sample(self, east, south, *, raw=False):
        x = (np.array([east, south]) - [4599.8, 6361.6]) @ [.082, -.997]
        if 0 < x < 80:
            return 58.4 if raw else 48.0
        if x < -16:
            return 58.0
        if x > 96:
            return 56.74
        if raw:
            return 57.3 + max(0., min(1., (-x-5)/10)) * .38 if x < 0 else 57.3
        return 56.0


class ConstructionSpansTest(unittest.TestCase):
    def test_rebuild_missing_deck_and_connect_supports(self):
        parts = example()
        self.assertTrue(spans.matches('rondo', parts))
        result = spans.build(parts, {'roof_0': np.ones((1, 3, 3))}, Field())
        self.assertIsNotNone(result)
        deck = result['deck_0']
        self.assertAlmostEqual(5.67, float(deck[:, :, 1].max()), places=2)
        self.assertLess(float(result['wall_0'][:, :, 1].min()), -17.3)
        self.assertGreater(float(result['wall_0'][:, :, 1].max()), 4.8)
        for triangles in result.values():
            area = np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0],
                                            triangles[:, 2] - triangles[:, 0]), axis=1)
            self.assertTrue(np.all(area > 1e-5))
            self.assertEqual(np.dtype('<f4'), triangles.dtype)

    def test_deck_has_no_longitudinal_or_support_seams(self):
        parts = example()
        result = spans.build(parts, {'old': np.ones((1, 3, 3))}, Field())
        mesh = Mesh(parts[0])
        deck = result['deck_0']
        polygons = [Polygon(t[:, (0, 2)]) for t in deck]
        coverage = unary_union([p for p in polygons if p.area > 1e-5])
        for station in np.linspace(-16, 359.9, 376):
            for lateral in (-6, 0, 6):
                east, _, south = mesh.world([(station, 0, lateral)])[0]
                self.assertTrue(coverage.covers(Point(east, south)))
        deck_bottom = float(deck[:, :, 1].min())
        support_top = float(result['wall_0'][:, :, 1].max())
        self.assertLess(deck_bottom, support_top)

    def test_second_bridge_and_unverified_approach(self):
        parts = second_example()
        old = {'old': np.ones((1, 3, 3))}
        self.assertTrue(spans.matches('rondo', parts))
        result = spans.build(parts, old, Field(second=True))
        self.assertIsNotNone(result)
        self.assertAlmostEqual(15.91, float(result['deck_0'][:, :, 1].max()), places=2)
        broken = deepcopy(parts)
        broken[0]['transform'][4] += 1
        self.assertFalse(spans.matches('rondo', broken))
        class Unsafe(Field):
            def sample(self, east, south, *, raw=False):
                return 10 if not raw else super().sample(east, south, raw=True)
        self.assertIsNone(spans.build(parts, old, Unsafe(second=True)))

    def test_sloped_approach_matches_measured_profile(self):
        parts = third_example()
        self.assertTrue(spans.matches('rondo', parts))
        result = spans.build(parts, {'old': np.ones((1, 3, 3))}, ThirdField())
        self.assertIsNotNone(result)
        self.assertGreater(float(result['deck_0'][:, :, 1].max()), 57.9)
        self.assertLess(float(result['deck_0'][:, :, 1].max()), 58.2)

    def test_missing_opposite_approach_is_rejected(self):
        class MissingOpposite(Field):
            def sample(self, east, south, *, raw=False):
                x = (np.array([east, south]) - self.anchor) @ self.axis
                if raw and x > self.length:
                    return float('nan')
                return super().sample(east, south, raw=raw)
        self.assertIsNone(spans.build(example(), {'old': np.ones((1, 3, 3))}, MissingOpposite()))

    def test_rejects_foreign_and_modified_groups(self):
        parts = example()
        self.assertFalse(spans.matches('taego', parts))
        parts[3]['transform'][4] += 1
        self.assertFalse(spans.matches('rondo', parts))
        parts = example()
        parts.append(deepcopy(parts[0]))
        self.assertFalse(spans.matches('rondo', parts))

    def test_missing_or_unsafe_evidence_keeps_old_geometry(self):
        parts = example()
        self.assertIsNone(spans.build(parts, {}, Field()))
        parts[0]['local_bounds_m'] = [0, 0, 0, 1, 1, 1]
        self.assertIsNone(spans.build(parts, {'roof_0': np.ones((1, 3, 3))}, Field()))
        class Missing(Field):
            def sample(self, east, south, *, raw=False):
                return float('nan')
        self.assertIsNone(spans.build(example(), {'roof_0': np.ones((1, 3, 3))}, Missing()))


if __name__ == '__main__':
    unittest.main()

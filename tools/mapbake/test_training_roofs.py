import unittest
import numpy as np
from shapely.geometry import Point, Polygon
import training_roofs as subject


def sample():
    parts = []
    for x, height in [(3265.31, 8.39), (3268.25, 8.63), (3274.09, 9.2), (3279.93, 8.63), (3282.87, 8.28)]:
        parts.append({'name': subject.BEAM, 'transform': [1, 0, 0, 1, x, 3443.85],
                      'origin_height_m': height, 'local_bounds_m': [-.15, 0, -.11, .15, 48.12, .11]})
    for name, count in subject.COUNTS.items():
        if name == subject.BEAM:
            continue
        for _ in range(count):
            part = {'name': name, 'transform': [1, 0, 0, 1, 3274.09, 3452.1]}
            if name == 'BM_DES_Dock_Roof':
                part['roof_facets'] = [{'outlines': [[(3268,3444),(3270,3444),(3270,3447),(3268,3447),(3268,3444)], [(3271,3444),(3272,3444),(3272,3447),(3271,3447),(3271,3444)]]}]
            parts.append(part)
    return parts


class Field:
    def sample(self, x, z, *, raw=False):
        return 9.3 if raw else 1.0


class TrainingRoofsTest(unittest.TestCase):
    def test_supported_patches_and_preserves_old(self):
        parts = sample()
        old = {'wall_0': np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], dtype='<f4')}
        self.assertTrue(subject.matches('sanhok', parts))
        result = subject.build(parts, old, Field())
        self.assertGreater(len(result['roof_0']), 60)
        self.assertGreater(len(result['wall_0']), len(old['wall_0']))
        np.testing.assert_array_equal(old['wall_0'], result['wall_0'][:1])
        self.assertLessEqual(result['roof_0'][:, :, 1].max(), 9.6)
        triangles = result['roof_0']
        areas = np.linalg.norm(np.cross(triangles[:, 1]-triangles[:, 0], triangles[:, 2]-triangles[:, 0]), axis=1)
        self.assertTrue(np.all(areas > 0))
        roof = [Polygon(face[:, (0, 2)]) for face in triangles[60:]]
        self.assertTrue(any(face.covers(Point(3269, 3445)) for face in roof))
        self.assertFalse(any(face.covers(Point(3271.5, 3445)) for face in roof))
        self.assertAlmostEqual(3.5, result['wall_0'][1:, :, 1].min(), places=4)

    def test_exception_and_unrelated_group(self):
        parts = sample()
        self.assertFalse(subject.matches('erangel', parts))
        shifted = sample()
        for part in shifted[:5]:
            part['transform'][4] += 2
        self.assertFalse(subject.matches('sanhok', shifted))
        parts.append({'name': 'unrelated', 'transform': [1, 0, 0, 1, 0, 0]})
        self.assertFalse(subject.matches('sanhok', parts))
        self.assertIsNone(subject.build(sample(), {'roof_1': np.ones((1, 3, 3))}, Field()))
        class LowField(Field):
            def sample(self, x, z, *, raw=False): return 1.0
        self.assertIsNone(subject.build(sample(), {}, LowField()))

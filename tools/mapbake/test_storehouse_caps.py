import unittest
from types import SimpleNamespace
import numpy as np
from shapely.geometry import Point
import storehouse_caps as caps


def scene():
    body = dict(name=caps.BODY, transform=[.7071,.7071,-.7071,.7071,2376.17,6242.71],
                origin_height_m=16.88, local_bounds_m=[-9.47,-5.84,-3.01,9.47,5.84,7.63])
    rows = [(.5429,.5429,-.9341,.9341,2373.99,6240.24),
            (.5429,.5429,-.9341,.9341,2382.90,6249.15),
            (-.5573,-.5573,.9722,-.9722,2373.70,6240.52),
            (-.5573,-.5573,.967,-.967,2369.28,6236.10),
            (.5713,.5713,-.9341,.9341,2378.55,6244.80),
            (-.5713,-.5713,.9341,-.9341,2378.16,6244.98)]
    parts = [body]
    for i, row in enumerate(rows):
        m = np.array(row[:4]).reshape(2,2)
        ring = np.array([[-7.96,-4.44],[.09,-4.44],[.09,.03],[-7.96,.03]]) @ m + row[4:]
        parts.append(dict(name=caps.A if i < 4 else caps.B, transform=row,
                          origin_height_m=24.19, local_bounds_m=caps.A_BOUNDS if i < 4 else caps.B_BOUNDS,
                          outlines=[ring.tolist()]))
    return parts


class Field:
    def sample(self, east, south, *, raw=False):
        return 24.5 if raw else 16.


def companion(parts):
    body, sheet = parts[0], parts[1]
    xy = np.asarray(sheet['outlines'][0])
    matrix = np.asarray(body['transform'][:4]).reshape(2, 2)
    z = ((xy - body['transform'][4:]) @ np.linalg.inv(matrix))[:, 1]
    y = body['origin_height_m'] + 7.57 - .34 * np.abs(z)
    points = np.column_stack((xy[:, 0], y, xy[:, 1]))
    return np.asarray([points[[0, 1, 2]], points[[0, 2, 3]]], dtype='<f4')


class StorehouseCapsTest(unittest.TestCase):
    def test_existing_sloped_roof_is_covered(self):
        roof = np.array([[[0,22.6,0],[8,22.6,0],[8,24.51,5]],
                         [[0,22.6,0],[8,24.51,5],[0,24.51,5]]], dtype='<f4')
        covered = caps._covered({'roof_0': roof}, 24.19, (0, 0, 8, 5))
        self.assertTrue(covered.covers(Point(4, 2)))
        self.assertAlmostEqual(40, covered.area)

    def test_missing_sample_preserves_layers_and_adds_bounded_roof(self):
        parts = scene()
        wall = np.array([[[1,2,3],[2,2,3],[1,3,3]]], dtype='<f4')
        result = caps.restore(parts, {'wall_0': wall, 'roof_0': companion(parts)}, Field())
        self.assertIsNotNone(result)
        roof = result['roof_0']
        self.assertGreater(len(roof), 0)
        self.assertTrue(np.all((roof[:,:,1] >= 22.60) & (roof[:,:,1] <= 24.51)))
        self.assertGreater(np.ptp(roof[:,:,1]), 1.0)
        self.assertTrue(np.all(np.linalg.norm(np.cross(roof[:,1]-roof[:,0], roof[:,2]-roof[:,0]), axis=1) > 0))
        self.assertEqual({'roof_0'}, set(result))

    def test_mixed_or_displaced_family_is_rejected(self):
        parts = scene()
        self.assertTrue(caps.matches('taego', parts))
        self.assertFalse(caps.matches('erangel', parts))
        self.assertFalse(caps.matches('taego', parts + [dict(name='unrelated')]))
        altered = scene(); altered[1]['transform'] = list(altered[1]['transform']); altered[1]['transform'][4] += 3
        self.assertFalse(caps.matches('taego', altered))

    def test_covered_roof_and_unsupported_surface_are_unchanged(self):
        parts = scene()
        # A large existing horizontal roof covers all four sheets.
        roof = np.array([[[2350,24.3,6220],[2400,24.3,6220],[2400,24.3,6270]],
                         [[2350,24.3,6220],[2400,24.3,6270],[2350,24.3,6270]]],dtype='<f4')
        self.assertIsNone(caps.restore(parts, {'roof_0':roof}, Field()))
        self.assertIsNone(caps.restore(parts, {}, SimpleNamespace(sample=lambda *a, **k: 16.)))

    def test_existing_geometry_is_not_replaced(self):
        parts = scene()
        roof = np.array([[[2378,24.3,6240],[2388,24.3,6240],[2388,24.3,6245]],
                         [[2378,24.3,6240],[2388,24.3,6245],[2378,24.3,6245]]],dtype='<f4')
        base = companion(parts)
        without = caps.restore(parts, {'roof_0': base}, Field())['roof_0']
        with_roof = caps.restore(parts, {'roof_0': np.concatenate([roof, base])}, Field())['roof_0']
        area = lambda a: np.linalg.norm(np.cross(a[:,1]-a[:,0], a[:,2]-a[:,0]), axis=1).sum()
        self.assertLess(area(with_roof), area(without))

    def test_no_companion_slope_does_not_invent_flat_roof(self):
        self.assertIsNone(caps.restore(scene(), {}, Field()))

if __name__ == '__main__':
    unittest.main()

import unittest
import numpy as np
import east_paths as target


class Field:
    def sample(self, east, south, raw=False):
        p = np.array([east, south]) - target.ORIGIN
        t = float(p @ target.AXIS)
        if abs(t) >= 61.9:
            return 7.8
        if abs(t) > 58:
            return 7.8 if not raw else 9.5
        if raw:
            return 9.1 if abs(t) < 24 else 9.6
        return -5.0


def parts():
    return [dict(name=n, transform=list(t), origin_height_m=h,
                 local_bounds_m=list(b)) for n, t, h, b in target.SITE]


class BridgeTest(unittest.TestCase):
    def test_open_span_and_bank_contact(self):
        old = {'wall_0': np.ones((116, 3, 3)), 'roof_0': np.ones((6, 3, 3))}
        self.assertTrue(target.matches('rondo', parts()))
        result = target.build(parts(), old, Field())
        self.assertIsNotNone(result)
        faces = result['deck_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertGreater(faces[:, :, 1].min(), 7.4)
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 1e-5))
        stations = (faces[:, :, [0, 2]] - target.ORIGIN) @ target.AXIS
        self.assertLessEqual(stations.min(), -62)
        self.assertGreaterEqual(stations.max(), 62)

    def test_unrecognized_and_unsafe_field(self):
        p = parts()
        self.assertFalse(target.matches('erangel', p))
        p[0]['transform'][4] += 1
        self.assertFalse(target.matches('rondo', p))
        class Unsafe(Field):
            def sample(self, east, south, raw=False):
                return 50.
        self.assertIsNone(target.build(parts(), {'wall_0': np.ones((116, 3, 3)), 'roof_0': np.ones((6, 3, 3))}, Unsafe()))


if __name__ == '__main__':
    unittest.main()

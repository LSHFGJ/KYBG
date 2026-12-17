import unittest
import numpy as np

import forklift_spans as spans
from test_castle_spans import hits


def sample_parts():
    result = []
    for name, transform in spans.SITES:
        if name == spans.FORK:
            result.append(dict(name=name, transform=transform, origin_height_m=34.3,
                               local_bounds_m=spans.FORK_BOUNDS))
            continue
        a, b, c, d, x, z = transform
        side = ([(16.35, 9.8), (27, 9.8), (29, 12), (45, 12)]
                if name == spans.bridge.A else
                [(-16.35, 9.8), (-6, 9.8), (-3, 14.3), (3, 14.3), (6, 9.8), (16.35, 9.8)])
        def world(points):
            return [(x+a*u+c*v, z+b*u+d*v) for u, v in points]
        outline = world(side + [(u, -v) for u, v in reversed(side)])
        lo, hi = (24.5, 45) if name == spans.bridge.A else (-8.2, 8.2)
        pier = world([(lo, -8), (lo, 8), (hi, 8), (hi, -8)])
        result.append(dict(name=name, transform=transform, origin_height_m=33.4,
                           local_bounds_m=spans.bridge.BOUNDS[name], outlines=[outline],
                           sections=[dict(height_m=27.5, segments=[pier[0]+pier[1], pier[2]+pier[3]])]))
    return result


class Field:
    def sample(self, east, south, *, raw):
        return 16.7


class ForkliftSpansTest(unittest.TestCase):
    def test_open_spans_connected_deck_and_ground(self):
        old = {'wall_0': np.array([[[3337, 20, 1312], [3337, 30, 1312],
                                     [3337, 20, 1313]]], dtype='<f4')}
        out = spans.build(sample_parts(), old, Field())
        self.assertTrue(out)
        self.assertFalse(hits(out['wall_0'], 3337, 1312.5))
        for x in np.linspace(3244, 3463, 120):
            z = 1313.42 - .0523/.9986*(x-3321.08)
            self.assertTrue(any(abs(y-34.24) < .01 for y in hits(out['deck_0'], x, z)))
        self.assertAlmostEqual(16.5, float(out['wall_0'][:, :, 1].min()), places=2)
        for faces in out.values():
            a, b, c = faces.transpose(1, 0, 2)
            self.assertTrue((np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0).all())
            self.assertEqual(np.dtype('<f4'), faces.dtype)

    def test_preserves_forklift_at_surveyed_location(self):
        p = sample_parts()[0]
        faces = spans._forklift(p)
        self.assertLess(float(faces[:, :, 0].min()), 3294.38)
        self.assertGreater(float(faces[:, :, 0].max()), 3294.38)
        self.assertAlmostEqual(36.94, float(faces[:, :, 1].max()), places=2)

    def test_rejects_other_map_mixed_and_unknown_geometry(self):
        p = sample_parts()
        self.assertTrue(spans.matches('vikendi', p))
        self.assertFalse(spans.matches('rondo', p))
        self.assertFalse(spans.matches('vikendi', p + [p[0]]))
        p[0] = dict(p[0], transform=[1, 0, 0, 1, 0, 0])
        self.assertFalse(spans.matches('vikendi', p))
        p = sample_parts()
        p[0]['local_bounds_m'] = [0]*6
        self.assertIsNone(spans.build(p, {'wall_0': []}, Field()))

    def test_rejects_bad_terrain(self):
        class BadField:
            def sample(self, east, south, *, raw):
                return float('nan')
        self.assertIsNone(spans.build(sample_parts(), {'wall_0': []}, BadField()))


if __name__ == '__main__':
    unittest.main()

import unittest
from unittest.mock import patch

import numpy as np

import solar_landings as solar


def rectangle(x, z, *, width, depth):
    return [[x, z], [x+width, z], [x+width, z+depth], [x, z+depth], [x, z]]


def plate(x, z, *, width, depth, height):
    a, b, c, d, _ = rectangle(x, z, width=width, depth=depth)
    return np.array([[[*a[:1], height, a[1]], [b[0], height, b[1]], [c[0], height, c[1]]],
                     [[a[0], height, a[1]], [c[0], height, c[1]], [d[0], height, d[1]]]], dtype=np.float32)


def fixture():
    def part(name, x):
        return dict(name=name, transform=[1, 0, 0, 1, x, 0], origin_height_m=23.24,
                    key=str(x)+name, model=name, sections=[], outlines=[])
    islands = [part(solar.ISLAND, x) for x in (0, 90, 180)]
    for item in islands:
        item['outlines'] = [rectangle(item['transform'][4], 0, width=70, depth=65)]
        item['local_bounds_m'] = solar.ISLAND_BOUNDS
        item['sections'] = [dict(height_m=22.59, segments=[[0, 0, 1, 1]])]
    ramp = part(solar.RAMP, -10)
    ramp['outlines'] = [rectangle(-10, 0, width=10, depth=13)]
    ramp['local_bounds_m'] = solar.RAMP_BOUNDS
    ramp['origin_height_m'] = 23.75
    ramp['sections'] = [dict(height_m=19.95, segments=[[0, 0, 1, 1]]),
                        dict(height_m=21.05, segments=[[0, 0, 1, 1]])]
    catwalks = [part(solar.CATWALK, 300+i) for i in range(12)]
    old = {'slab_1': np.concatenate([*(plate(x, 0, width=70, depth=65, height=21.05) for x in (0, 90, 180)),
                                     plate(-10, 0, width=10, depth=13, height=21.05)]),
           'slab_-1': plate(0, 0, width=70, depth=65, height=-3.15),
           'slab_2': plate(0, 0, width=70, depth=65, height=22.59),
           'wall_0': plate(0, 0, width=1, depth=1, height=10), 'roof_2': plate(0, 0, width=1, depth=1, height=24.5)}
    return islands + [ramp] + catwalks, old


class Field:
    def sample(self, x, z, *, raw=False):
        return 24.5 if raw else 8


class SolarLandingsTests(unittest.TestCase):
    def setUp(self):
        self.parts, self.old = fixture()
        self.ramp_faces = plate(-10, 0, width=10, depth=13, height=21.05)

    def build(self):
        with patch.object(solar, '_ramp_slab', return_value=self.ramp_faces):
            return solar.build(self.parts, self.old, Field())

    def test_removes_foreign_floor_and_preserves_all_other_layers(self):
        self.assertTrue(solar.matches('deston', self.parts))
        result = self.build()
        np.testing.assert_array_equal(result['slab_1'], self.ramp_faces)
        for key in self.old.keys() - {'slab_1'}:
            np.testing.assert_array_equal(result[key], self.old[key])
        for faces in result.values():
            self.assertEqual(np.float32, faces.dtype)
            self.assertTrue(np.isfinite(faces).all())
            self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 0).all())

    def test_excludes_mixed_or_invalid_families(self):
        self.assertFalse(solar.matches('erangel', self.parts))
        self.assertFalse(solar.matches('deston', self.parts + [dict(name='unknown')]))
        self.parts[0]['transform'][0] = float('nan')
        self.assertFalse(solar.matches('deston', self.parts))

    def test_keeps_true_island_level_and_rejects_unrelated_slab(self):
        self.parts[0]['sections'].append(dict(height_m=21.05, segments=[[0, 0, 1, 1]]))
        self.assertIsNone(self.build())
        self.parts[0]['sections'].pop()
        self.old['slab_1'] = plate(0, 0, width=1, depth=1, height=21.05)
        self.assertIsNone(self.build())

    def test_rejects_unconfirmed_surface_and_missing_ramp_coverage(self):
        class LowField:
            def sample(self, x, z, *, raw=False):
                return 20
        with patch.object(solar, '_ramp_slab', return_value=self.ramp_faces):
            self.assertIsNone(solar.build(self.parts, self.old, LowField()))
        self.ramp_faces = plate(-30, 0, width=10, depth=13, height=21.05)
        self.assertIsNone(self.build())

    def test_preserves_unrelated_geometry_in_the_same_layer(self):
        other = plate(15, 15, width=2, depth=2, height=18)
        self.old['slab_1'] = np.concatenate([self.old['slab_1'], other])
        self.assertIsNone(self.build())


if __name__ == '__main__':
    unittest.main()

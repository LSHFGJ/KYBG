import unittest

import numpy as np

import apartment_caps as caps
from forms import Mesh
from survey import heights


class Surface:
    def __init__(self, height):
        self.height = height

    def sample(self, x, z, *, raw):
        if not raw:
            raise AssertionError('expected DSM')
        return np.full(x.shape, self.height)


def fixture(site):
    x, z, real, fake = site
    transform = [0., 1., -1., 0., x, z]
    names = [caps.F01, caps.F03] + [caps.F02] * real + [caps.FAKE] * fake
    parts = [dict(name=name, transform=transform[:]) for name in names]
    parts[1].update(origin_height_m=39.74, local_bounds_m=caps.BOUNDS.tolist())
    mesh = Mesh(parts[1])
    # A six-face hip roof reaching the top while its eaves intersect the floor.
    a, b, c, d = (-22.35, .05, -26.84), (22.5, .05, -26.84), (22.5, .05, 26.49), (-22.35, .05, 26.49)
    e, f = (-4.2, 3.72, 0), (4.3, 3.72, 0)
    for triangle in ((a, b, e), (b, f, e), (b, c, f), (c, d, f), (d, e, f), (d, a, e)):
        mesh.triangle(triangle, role='roof')
    parts[1]['outlines'] = [mesh.world([a, b, c, d, a])[:, ::2]]
    old = {'roof_10': mesh.faces('roof_0'),
           'wall_10': np.array([[[0, 39.88, 0], [0, 43.46, 0], [1, 43.46, 0]]], dtype='<f4'),
           'slab_10': np.array([[[0, 39.66, 0], [0, 39.88, 0], [1, 39.88, 0]]], dtype='<f4'),
           'wall_0': np.ones((1, 3, 3), dtype='<f4')}
    return parts, old


class ApartmentCapsTest(unittest.TestCase):
    def test_verified_placements_replace_only_false_roof(self):
        for site in caps.SITES:
            with self.subTest(site=site):
                parts, old = fixture(site)
                self.assertTrue(caps.matches('haven', parts))
                result = caps.build(parts, old, Surface(43.46))
                self.assertIsNotNone(result)
                for key in ('wall_10', 'slab_10', 'wall_0'):
                    np.testing.assert_array_equal(old[key], result[key])
                roof = result['roof_10']
                self.assertEqual(np.dtype('<f4'), roof.dtype)
                self.assertAlmostEqual(43.46, float(roof[:, :, 1].max()), places=2)
                area = np.linalg.norm(np.cross(roof[:, 1]-roof[:, 0], roof[:, 2]-roof[:, 0]), axis=1)
                self.assertTrue(np.all(area > 1e-5))
                self.assertLess(np.ptp(roof[:, :, 1]), .1)
                probe = Mesh(parts[1]).world([[-10, 0, 0], [0, 0, 0], [10, 0, 0], [30, 0, 0]])[:, ::2]
                hits = heights(roof, probe)
                self.assertTrue(np.isfinite(hits[:3]).all())
                self.assertFalse(np.isfinite(hits[3]))

    def test_unknown_or_mixed_group_does_not_match(self):
        parts, old = fixture(caps.SITES[0])
        self.assertFalse(caps.matches('erangel', parts))
        self.assertFalse(caps.matches('haven', parts + [dict(name='other', transform=parts[0]['transform'])]))
        self.assertFalse(caps.matches('haven', parts[:-1]))
        parts[0]['transform'][4] += 1
        self.assertFalse(caps.matches('haven', parts))
        self.assertIsNone(caps.build(parts, old, None))

    def test_unverified_geometry_is_untouched(self):
        parts, old = fixture(caps.SITES[1])
        old['roof_10'] = old['roof_10'][:2]
        self.assertIsNone(caps.build(parts, old, None))

    def test_inconsistent_dsm_is_untouched(self):
        parts, old = fixture(caps.SITES[1])
        self.assertIsNone(caps.build(parts, old, Surface(42.8)))
        self.assertIsNone(caps.build(parts, old, Surface(float('nan'))))
        self.assertIsNone(caps.build(parts, old, None))

    def test_observed_620_725_roof(self):
        parts, old = fixture(caps.SITES[1])
        a = [646.65002, 39.79, 703.15161]
        b = [593.31665, 39.79, 703.23157]
        c = [593.38385, 39.79, 748.07697]
        d = [646.71729, 39.79, 747.99701]
        e = [615.77295, 43.46, 725.62067]
        f = [624.26093, 43.46, 725.60791]
        old['roof_10'] = np.array([[a, b, e], [a, e, f], [b, c, e],
                                   [c, d, f], [c, f, e], [d, a, f]], dtype='<f4')
        parts[1]['outlines'] = [np.array([a, b, c, d, a])[:, ::2]]
        result = caps.build(parts, old, Surface(43.5))
        self.assertIsNotNone(result)
        roof = result['roof_10']
        hit = heights(roof, np.array([[620.05, 725.34], [600., 710.], [650., 725.]]))
        self.assertTrue(np.isfinite(hit[:2]).all())
        self.assertFalse(np.isfinite(hit[2]))
        self.assertAlmostEqual(43.46, float(hit[0]), places=2)

    def test_positions_use_only_absolute_tolerance(self):
        parts, _ = fixture(caps.SITES[1])
        for part in parts:
            part['transform'][4] += .021
        self.assertFalse(caps.matches('haven', parts))
        parts, _ = fixture(caps.SITES[1])
        parts[0]['transform'][4] += .002
        self.assertFalse(caps.matches('haven', parts))


if __name__ == '__main__':
    unittest.main()

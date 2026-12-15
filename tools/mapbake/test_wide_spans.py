import unittest

import numpy as np

import wide_spans
from forms import Mesh
from survey import heights


NAME = 'SM_NE_Bridge_Wide24m_Off'
SITES = [(0., 1., -1., 0., 4523.87, 3385.33),
         (0., -1., -1., 0., 4523.86, 3806.86)]
BOUNDS = [0., -24.81, -4.3, 56., 12.34, .33]


def part(site):
    p = {'name': NAME, 'transform': site, 'origin_height_m': 31.95,
         'local_bounds_m': BOUNDS}
    footprint = [(0, -12.34), (0, 12.34), (56, 12.34), (56, -12.34),
                 (48, -12.34), (48, -13), (54.3, -14.11), (54.07, -15.45),
                 (52.65, -23.49), (52.42, -24.81), (43.5, -23.18),
                 (40.92, -22.39), (12.97, -13.26), (10.86, -12.74), (8, -12.34)]
    p['outlines'] = [Mesh(p).world([(x, 0, z) for x, z in footprint])[:, ::2]]
    return p


class Field:
    def __init__(self, site, *, blocked=False):
        self.site = site
        self.blocked = blocked

    def sample(self, east, south, *, raw):
        length = (south - self.site[5]) * self.site[1]
        if raw or length <= -8 or length >= 64 or (east > 4538 and length > 59):
            return 32.3
        if self.blocked:
            return 35.
        return 22.3 if 10 < length < 46 else 29.


def original(site):
    east, south = site[4:]
    return {'wall_0': np.array([[[east, 24.65, south],
                                 [east + 10., 24.65, south],
                                 [east, 32.28, south]]], dtype='<f4'),
            'roof_0': np.array([[[east, 27.65, south],
                                 [east + 10., 27.65, south],
                                 [east, 32.28, south + 28 * site[1]]]], dtype='<f4')}


class WideSpanTests(unittest.TestCase):
    def test_pure_surveyed_spans_replace_roof_and_join_ground(self):
        for site in SITES:
            with self.subTest(site=site):
                p = part(site)
                self.assertTrue(wide_spans.matches('rondo', [p]))
                result = wide_spans.build([p], original(site), Field(site))
                self.assertIsNotNone(result)
                deck = result['deck_0']
                self.assertEqual(np.dtype('<f4'), deck.dtype)
                self.assertAlmostEqual(32.28, float(deck[:, :, 1].max()), places=2)
                self.assertEqual(0, len(result.get('roof_0', [])))
                self.assertGreater(len(result['wall_0']), 0)
                axis = (deck[:, :, 2] - site[5]) * site[1]
                self.assertAlmostEqual(-8., float(axis.min()), places=2)
                self.assertAlmostEqual(64., float(axis.max()), places=2)
                area = np.linalg.norm(np.cross(deck[:, 1] - deck[:, 0],
                                               deck[:, 2] - deck[:, 0]), axis=1)
                self.assertTrue(np.all(area > 0))
                flat_top = deck[np.all(np.abs(deck[:, :, 1] - 32.28) < .001, axis=1)]
                normals = np.cross(flat_top[:, 1] - flat_top[:, 0],
                                   flat_top[:, 2] - flat_top[:, 0])
                self.assertTrue(np.all(normals[:, 1] > 0))
                width = (deck[:, :, 0] - site[4]) * site[2]
                self.assertLess(float(width.min()), -24.7)
                self.assertGreater(float(width.max()), 12.33)
                for endpoint in (-8., 64.):
                    at_end = np.abs(axis - endpoint) < .001
                    self.assertTrue(np.all(deck[:, :, 1][at_end] <= 32.21))

    def test_side_exit_retains_projection_and_clears_the_roof_below_it(self):
        p = part(SITES[0])
        mesh = Mesh(p)
        old = original(SITES[0])
        old['roof_0'] = np.array([mesh.world([(20, -1, -10), (30, -1, -20),
                                             (40, -2, -20)])], dtype='<f4')
        result = wide_spans.build([p], old, Field(SITES[0]))
        self.assertNotIn('roof_0', result)
        path = [(20, 0, -13), (35, 0, -17), (49, 0, -20), (53, 0, -19),
                (55, 0, -19.25), (58, 0, -19.9)]
        y = heights(result['deck_0'], mesh.world(path)[:, ::2])
        np.testing.assert_allclose(y, 32.28, atol=.12)
        self.assertGreater(float(result['deck_0'][:, :, 1].min()), 31.8)

    def test_exit_without_matching_outline_or_bank_is_rejected(self):
        site = SITES[0]
        p = part(site)
        class MissingBank(Field):
            def sample(self, east, south, *, raw):
                if east > 4538 and not raw:
                    return 18.
                return super().sample(east, south, raw=raw)
        self.assertIsNone(wide_spans.build([p], original(site), MissingBank(site)))
        p['outlines'] = [p['outlines'][0][:5]]
        self.assertIsNone(wide_spans.build([p], original(site), Field(site)))

    def test_both_mirrored_exits_reach_the_continuous_bank_across_their_width(self):
        # Early high terrain samples near the lip can mask a ravine in the GLB.
        for site in SITES:
            p = part(site)
            deck = wide_spans.build([p], original(site), Field(site))['deck_0']
            side = np.array([.17393, .98476])
            along = np.array([.98476, -.17393])
            points = []
            for offset in np.linspace(-2.9, 2.9, 13):
                end = 8. - offset * 2 / 3 - .05
                for distance in np.linspace(0., end, 41):
                    x, z = [53.36, -19.47] + offset * side + distance * along
                    points.append((x, 0., z))
            y = heights(deck, Mesh(p).world(points)[:, ::2])
            np.testing.assert_allclose(y, 32.28, atol=.12)

    def test_mixed_wrong_site_and_blocked_are_rejected(self):
        p = part(SITES[0])
        self.assertFalse(wide_spans.matches('erangel', [p]))
        self.assertFalse(wide_spans.matches('rondo', [p, {'name': 'curve'}]))
        self.assertFalse(wide_spans.matches('rondo', [part((0, 1, -1, 0, 0, 0))]))
        self.assertFalse(wide_spans.matches('rondo', [part((0, -1, 1, 0, 4338.53, 3778.55))]))
        self.assertIsNone(wide_spans.build([p], original(SITES[0]),
                                            Field(SITES[0], blocked=True)))
        extra = {**original(SITES[0]), 'deck_0': np.zeros((1, 3, 3))}
        self.assertIsNone(wide_spans.build([p], extra, Field(SITES[0])))


if __name__ == '__main__':
    unittest.main()

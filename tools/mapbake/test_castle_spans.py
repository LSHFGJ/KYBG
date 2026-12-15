import unittest
import numpy as np
import castle_spans as spans


def parts():
    pieces = []
    for n, t in spans.SITES:
        base = dict(name=n, transform=t, origin_height_m=33.4, local_bounds_m=spans.BOUNDS[n])
        a, b, c, d, x, z = t
        side = [(16.35, 9.8), (27., 9.8), (29., 12.), (45., 12.)] if n == spans.A else [
            (-16.35, 9.8), (-6., 9.8), (-3., 14.3), (3., 14.3), (6., 9.8), (16.35, 9.8)]
        polygon = side + [(u, -v) for u, v in reversed(side)]
        base["outlines"] = [[(x+a*u+c*v, z+b*u+d*v) for u, v in polygon]]
        lo, hi = (24.5, 45.) if n == spans.A else (-8.2, 8.2)
        pier = [(x+a*u+c*v, z+b*u+d*v) for u, v in [(lo, -8), (lo, 8), (hi, 8), (hi, -8)]]
        base["sections"] = [dict(height_m=27.5, segments=[pier[0]+pier[1], pier[2]+pier[3]])]
        pieces.append(base)
    return pieces


class Field:
    def sample(self, east, south, *, raw):
        return 16.7


def hits(faces, x, z):
    hits = []
    for tri in faces:
        a, b, c = tri.astype(float)
        matrix = np.array([[b[0]-a[0], c[0]-a[0]], [b[2]-a[2], c[2]-a[2]]])
        if abs(np.linalg.det(matrix)) < 1e-9:
            continue
        u, v = np.linalg.solve(matrix, [x-a[0], z-a[2]])
        if u >= -1e-6 and v >= -1e-6 and u+v <= 1+1e-6:
            hits.append(a[1]+u*(b[1]-a[1])+v*(c[1]-a[1]))
    return hits


class CastleSpansTest(unittest.TestCase):
    def test_keeps_wide_landings_over_piers_but_no_wings_between_them(self):
        placed = parts()
        deck = spans.build(placed, {"roof_0": []}, Field())["deck_0"]
        frame = spans.Mesh(placed[2])
        for along, side, present in ((0., 13.5, True), (13., 9.4, True), (13., 12., False)):
            x, _, z = frame.world([(along, 0., side)])[0]
            self.assertEqual(present, bool(hits(deck, x, z)))

    def test_matching_is_exact_and_rejects_mixed(self):
        p = parts()
        self.assertTrue(spans.matches('vikendi', p))
        self.assertFalse(spans.matches('rondo', p))
        self.assertFalse(spans.matches('vikendi', p + [dict(name='SM_DO_Forklift', transform=[1]*6)]))
        p[0]['transform'] = [1, 0, 0, 1, 0, 0]
        self.assertFalse(spans.matches('vikendi', p))

    def test_continuous_open_crossing_and_grounded_piers(self):
        old = {'roof_2': np.array([[[0, 36.25, 0], [1, 36.25, 0],
                                    [0, 36.25, 1]]], dtype='<f4')}
        out = spans.build(parts(), old, Field())
        self.assertNotIn('roof_2', out)
        ends = np.array([[1585.71, 2647.10], [1594.69, 2818.52]])
        for t in np.linspace(.01, .99, 100):
            x, z = ends[0]*(1-t) + ends[1]*t
            heights = hits(out['deck_0'], x, z)
            self.assertEqual(1, sum(abs(y-34.24) < .01 for y in heights), t)
        # Between central and northern piers, the center line is open below deck.
        self.assertFalse(hits(out['wall_0'], 1591.2, 2751.8))
        self.assertAlmostEqual(16.5, float(out['wall_0'][:, :, 1].min()), places=2)
        for faces in out.values():
            a, b, c = faces.transpose(1, 0, 2)
            self.assertTrue((np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0).all())
            self.assertEqual(np.dtype('<f4'), faces.dtype)

    def test_vehicle_base_and_surviving_parapet_section_are_separate(self):
        out = spans.build(parts(), {"roof_0": []}, Field())
        # Placed truck base is 34.22 m. The deck should barely meet the tyres.
        self.assertAlmostEqual(34.24, max(hits(out["deck_0"], 1586.54, 2731.28)), delta=.01)
        frame = spans.Mesh(parts()[2])
        for side in (-9., 9.):
            x, _, z = frame.world([(0., 0., side)])[0]
            self.assertAlmostEqual(36.25, max(hits(out["wall_0"], x, z)), delta=.01)

    def test_rejects_ambiguous_terrain(self):
        class BadField:
            def sample(self, east, south, *, raw):
                return float('nan')
        self.assertIsNone(spans.build(parts(), {'wall_0': np.empty((0, 3, 3))}, BadField()))

    def test_short_landing_reaches_the_bank_without_extending_over_water(self):
        group = parts()
        end = spans.Mesh(group[0])
        bank = 33.8

        class Shore:
            def sample(self, east, south, *, raw):
                along = (np.array([east, south])-end.origin[::2]) @ end.basis[0, ::2]
                return bank if along > 43 else 16.7

        out = spans.build(group, {"roof_0": []}, Shore())
        for side in (-8., 0., 8.):
            points = end.world([(x, 0., side) for x in (45.2, 47., 49.4)])
            profile = [max(hits(out["deck_0"], e, s)) for e, _, s in points]
            self.assertAlmostEqual(profile[0], 34.24, delta=.03)
            self.assertAlmostEqual(profile[-1], bank, delta=.03)
            self.assertTrue(profile[0] > profile[1] > profile[2])
        other = spans.Mesh(group[1]).world([(47., 0., 0.)])[0]
        self.assertFalse(hits(out["deck_0"], *other[::2]))

    def test_unexpected_dimensions_leave_unchanged(self):
        p = parts()
        p[0]['local_bounds_m'] = [0]*6
        self.assertIsNone(spans.build(p, {'wall_0': np.empty((0, 3, 3))}, None))


if __name__ == '__main__':
    unittest.main()

import unittest
import numpy as np
from shapely.geometry import Polygon

from forms import prism
from survey import heights
import minor_crossings as crossing


def parts():
    values = []
    for name, transform in crossing.FRAMES:
        values.append({'name': name, 'transform': list(transform),
                       'origin_height_m': 5.49,
                       'local_bounds_m': crossing.BOUNDS[name]})
    return values


class Field:
    def sample(self, x, z, raw=False):
        if x < 5709:
            return 5.45
        if x > 5787:
            return 5.57
        return -1.0


class CrossingTests(unittest.TestCase):
    def test_complete_group_only(self):
        group = parts()
        self.assertTrue(crossing.matches('taego', group))
        self.assertFalse(crossing.matches('rondo', group))
        self.assertFalse(crossing.matches('taego', group[:-1]))
        group[2]['transform'][4] += 1
        self.assertFalse(crossing.matches('taego', group))
        self.assertFalse(crossing.matches('taego', parts() + [parts()[0]]))
        group = parts()
        group[-1]['name'] = 'SM_Tiger_Bridge_Small_Pillar_01'
        self.assertFalse(crossing.matches('taego', group))

    def test_deck_seams_width_support_and_open_waterway(self):
        out = crossing.build(parts(), {'wall_0': np.ones((1, 3, 3))}, Field())
        deck = out['deck_0']
        self.assertEqual(np.dtype('<f4'), deck.dtype)
        for x in (5708.99, 5728.49, 5747.99, 5767.49, 5786.99):
            self.assertTrue(np.any(np.isclose(deck[:, :, 0], x, atol=.02)))
        self.assertAlmostEqual(8.3, np.ptp(deck[:, :, 2]), places=2)
        self.assertLessEqual(deck[:, :, 1].max(), 5.58)
        wall = out['wall_0']
        for x in (5728.49, 5747.99, 5767.49):
            near = wall[np.any(abs(wall[:, :, 0] - x) < 1.01, axis=1)]
            self.assertTrue(np.any(np.isclose(near[:, :, 1], 3.48, atol=.001)))
            self.assertTrue(np.any(np.isclose(near[:, :, 1], 5.19, atol=.001)))
        middle = wall.mean(axis=1)
        self.assertFalse(np.any((middle[:, 0] > 5731) & (middle[:, 0] < 5744)
                                & (abs(middle[:, 2]-4241.19) < 3)
                                & (middle[:, 1] < 5.0)))
        area = np.linalg.norm(np.cross(deck[:, 1]-deck[:, 0], deck[:, 2]-deck[:, 0]), axis=1)
        self.assertTrue(np.all(area > 0))

    def test_reject_invalid_height_and_bank(self):
        group = parts()
        group[0]['origin_height_m'] += .5
        self.assertIsNone(crossing.build(group, {'wall_0': np.ones((1, 3, 3))}, Field()))
        class High(Field):
            def sample(self, x, z, raw=False): return 20.
        self.assertIsNone(crossing.build(parts(), {'wall_0': np.ones((1, 3, 3))}, High()))


class RotatedCrossingTests(unittest.TestCase):
    def group(self):
        return [{'name': name, 'transform': list(frame), 'origin_height_m': 8.6,
                 'local_bounds_m': crossing.BOUNDS[name]}
                for name, frame in crossing.ROTATED_FRAMES]

    def test_lower_junction_is_open_across_the_existing_transverse_road(self):
        frame = np.array([crossing.ROTATED_AXIS, crossing.ROTATED_SIDE])
        origin = np.asarray(crossing.ROTATED_ORIGIN)
        outline = np.array([[-7., -7.], [16.6, -7.], [18., 7.], [-5.6, 7.]])
        road = prism(Polygon(outline @ frame + origin), bottom=8.12, top=8.5)
        class Bank:
            def sample(self, x, z):
                return 8.24
        new = crossing.build(self.group(), {"wall_0": road}, Bank(), existing=road)
        points = np.array([[x, z] for x in (-4., 0., 5., 16.) for z in (-4.4, -2., 2., 4.4)])
        points = points @ frame + origin
        self.assertTrue(np.all(heights(new["wall_0"], points) < 8.5))
        self.assertFalse(np.any(np.isfinite(heights(new["deck_0"], points))))
        decks = np.concatenate([road, new["deck_0"]])
        for z in (-3.9, 0., 3.9):
            track = np.array([(x, z) for x in np.linspace(-14., 25., 1001)])
            surface = heights(decks, track @ frame + origin)
            self.assertTrue(np.all(surface > 8.2))
            self.assertLess(np.abs(np.diff(surface)).max(), .02)

    def test_both_cross_streets_cut_the_lower_rails_and_deck(self):
        frame = np.array([crossing.ROTATED_AXIS, crossing.ROTATED_SIDE])
        origin = np.asarray(crossing.ROTATED_ORIGIN)
        strips = []
        for start, height in [(-7., 8.5), (160., 8.4)]:
            outline = np.array([[start, -7], [start+23, -7], [start+25, 7], [start+2, 7]])
            strips.append(prism(Polygon(outline @ frame + origin), bottom=height-.38, top=height))

        class Bank:
            def sample(self, x, z):
                return 8.24

        retained = np.concatenate(strips)
        result = crossing.build(self.group(), {"wall_0": retained}, Bank(), existing=retained)
        xz = np.array([[x, z] for x in (164., 172., 182.) for z in (-4.4, 0., 4.4)])
        probes = xz @ frame + origin
        self.assertTrue(np.all(heights(result["wall_0"], probes) < 8.4))
        self.assertFalse(np.isfinite(heights(result["deck_0"], probes)).any())
        deck = np.concatenate([retained, result["deck_0"]])
        for z in (-4., 0., 4.):
            line = np.array([(x, z) for x in np.arange(150., 194., .03)])
            profile = heights(deck, line @ frame + origin)
            self.assertTrue(np.isfinite(profile).all())
            self.assertLess(np.max(abs(np.diff(profile))), .01)

    def test_real_group_deck_connects_banks_and_keeps_pier_gaps(self):
        class Banks:
            def sample(self, x, z, raw=False):
                axis = np.array([-.8136, .5814])
                station = np.dot(np.array([x-1673.97, z-3751.67]), axis)
                return float(np.interp(station, [-14.52, 0, 19.5, 156, 175.5, 194.38],
                                       [8.24, 6.48, -.7, -.63, 5.94, 8.51]))
        group = self.group()
        self.assertTrue(crossing.matches('taego', group))
        out = crossing.build(group, {'wall_0': np.ones((1, 3, 3))}, Banks())
        self.assertIsNotNone(out)
        deck = out['deck_0']
        origin = np.array([1673.97, 3751.67])
        axis = np.array([-.8136, .5814])
        station = (deck[:, :, (0, 2)] - origin) @ axis
        for x in (-14.52, 0, 19.5, 156, 175.5, 194.37):
            self.assertTrue(np.any(np.isclose(station, x, atol=.04)), x)
        self.assertTrue(np.any(np.isclose(deck[:, :, 1], 8.24, atol=.02)))
        self.assertTrue(np.any(np.isclose(deck[:, :, 1], 8.51, atol=.02)))
        width = (deck[:, :, (0, 2)] - origin) @ np.array([-.5814, -.8136])
        self.assertAlmostEqual(8.3, np.ptp(width), delta=.02)
        for layer in out.values():
            area = np.linalg.norm(np.cross(layer[:, 1]-layer[:, 0],
                                           layer[:, 2]-layer[:, 0]), axis=1)
            self.assertTrue(np.all(area > 0))
        wall = out['wall_0']
        center = wall.mean(axis=1)
        local = (center[:, (0, 2)] - origin) @ axis
        lateral = (center[:, (0, 2)] - origin) @ np.array([-.5814, -.8136])
        self.assertFalse(np.any((local > 23) & (local < 34) &
                                (abs(lateral) < 3) & (center[:, 1] < 8.2)))
        self.assertFalse(crossing.matches('taego', group[:-1]))
        self.assertFalse(crossing.matches('taego', group + [group[0]]))
        class High:
            def sample(self, x, z, raw=False): return 20.
        self.assertIsNone(crossing.build(group, {'wall_0': np.ones((1, 3, 3))}, High()))
        group[0]['transform'][4] += .1
        self.assertFalse(crossing.matches('taego', group))

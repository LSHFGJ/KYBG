import unittest

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

import curve_spans
from forms import prism
from survey import heights
from rules import replacement


def parts():
    name = 'SM_NE_Bridge_Curve_Angle30'
    frames = [(0.866, -0.5, 0.5, 0.866, 4429.41, 3288.69),
              (0.5, -0.866, 0.866, 0.5, 4423.96, 3294.15)]
    outlines = [[(4423.24, 3278.00356), (4435.58, 3299.37644),
                 (4436.86714, 3299.02588), (4436.86858, 3274.34946),
                 (4432.10014, 3274.77014), (4427.53252, 3275.99862)],
                [(4413.27356, 3287.98), (4434.64644, 3300.32),
                 (4435.58588, 3299.37286), (4423.24946, 3278.00142),
                 (4419.33014, 3280.74986), (4415.98862, 3284.09748)]]
    return [{'name': name, 'transform': frame, 'origin_height_m': 31.95,
             'local_bounds_m': [0, -12.34, -4.3, 13.63, 12.68, .33],
             'outlines': [outline]} for frame, outline in zip(frames, outlines)]


class Field:
    def __init__(self, *, blocked=False):
        self.blocked = blocked

    def sample(self, east, south, *, raw):
        return 32.3 if raw else (32.3 if self.blocked else 26.7)


def old():
    wall = np.array([[[4432., 24.65, 3287.], [4433., 24.65, 3287.],
                      [4433., 32.28, 3287.]]], dtype='<f4')
    return {'wall_0': wall, 'roof_0': wall.copy()}


class CurveSpanTests(unittest.TestCase):
    def test_old_surface_is_reused_without_masking_a_separate_level(self):
        square = Polygon([(4426, 3286), (4431, 3286), (4431, 3291), (4426, 3291)])
        surface = prism(square, bottom=31.92, top=32.3)
        layers = replacement("curve_span", parts(), old(), field=Field(),
                             fallback=None, existing={"deck_0": surface})
        deck = layers['deck_0']
        point = np.array([[4429., 3289.]])
        self.assertFalse(np.isfinite(heights(deck, point)[0]))
        self.assertTrue(np.isfinite(heights(deck, np.array([[4432., 3287.]]))[0]))
        higher = curve_spans.build(parts(), old(), Field(), existing=surface+np.array([0, 4, 0]))
        self.assertAlmostEqual(float(heights(higher['deck_0'], point)[0]), 32.28, places=2)

    def test_surveyed_pair_opens_underpass_and_joins_decks(self):
        group = parts()
        self.assertTrue(curve_spans.matches('rondo', group))
        result = curve_spans.build(group, old(), Field())
        self.assertIsNotNone(result)
        self.assertEqual({'deck_0'}, set(result))
        deck = result['deck_0']
        self.assertEqual(np.dtype('<f4'), deck.dtype)
        self.assertAlmostEqual(32.28, float(deck[:, :, 1].max()), places=2)
        self.assertAlmostEqual(31.90, float(deck[:, :, 1].min()), places=2)
        areas = np.linalg.norm(np.cross(deck[:, 1]-deck[:, 0], deck[:, 2]-deck[:, 0]), axis=1)
        self.assertTrue(np.all(areas > 0))
        top = deck[np.all(np.abs(deck[:, :, 1]-32.28) < .001, axis=1)]
        normals = np.cross(top[:, 1]-top[:, 0], top[:, 2]-top[:, 0])
        self.assertTrue(np.all(normals[:, 1] > 0))
        union = unary_union([Polygon(t[:, [0, 2]]) for t in top])
        for point in [(4432.7, 3287.9), (4429.41, 3288.69),
                      (4436.86, 3286.69), (4423.96, 3294.15)]:
            self.assertTrue(union.buffer(.04).covers(Point(*point)), point)

    def test_unknown_mixed_wrong_map_and_blocked_are_rejected(self):
        group = parts()
        self.assertFalse(curve_spans.matches('taego', group))
        self.assertFalse(curve_spans.matches('rondo', group[:1]))
        self.assertFalse(curve_spans.matches('rondo', group + [group[0]]))
        group[0]['transform'] = (1, 0, 0, 1, 0, 0)
        self.assertFalse(curve_spans.matches('rondo', group))
        self.assertIsNone(curve_spans.build(parts(), old(), Field(blocked=True)))
        self.assertIsNone(curve_spans.build(parts(), {**old(), 'deck_0': old()['wall_0']}, Field()))


if __name__ == '__main__':
    unittest.main()

import unittest

import numpy as np

import trailer_shells as trailers


class Field:
    def sample(self, east, south, *, raw=False):
        return np.full_like(east, 19.25 if raw else 14.87)


class TrailerTests(unittest.TestCase):
    def part(self):
        return {'name': 'Kiki_Trailer_02', 'transform': [1, 0, 0, 1, 100, 200],
                'origin_height_m': 14.87,
                'local_bounds_m': [-9.3, -1.48, 1.66, 1.63, 1.48, 4.38]}

    def test_missing_roof(self):
        result = trailers.restore(self.part(), {}, Field())
        roof = result['roof_0']
        np.testing.assert_allclose([roof[:, :, 0].min(), roof[:, :, 0].max(),
                                    roof[:, :, 2].min(), roof[:, :, 2].max(),
                                    roof[:, :, 1].max()],
                                   [90.7, 101.47, 198.58, 201.42, 19.25], atol=.001)
        self.assertTrue(np.all(np.linalg.norm(np.cross(roof[:, 1]-roof[:, 0],
                                                       roof[:, 2]-roof[:, 0]), axis=1) > 0))
        self.assertIn('deck_0', result)
        self.assertIn('wall_0', result)
        self.assertAlmostEqual(16.67, result['deck_0'][:, :, 1].max(), places=2)
        for faces in result.values():
            self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                           faces[:, 2]-faces[:, 0]), axis=1) > 0))

    def test_rejects_changed_bounds_and_overlapping_roof(self):
        part = self.part()
        part['local_bounds_m'][5] = 8
        self.assertIsNone(trailers.restore(part, {}, Field()))
        part = self.part()
        part['transform'][0] = 1.1
        self.assertIsNone(trailers.restore(part, {}, Field()))
        existing = np.array([[[99, 19, 199], [101, 19, 199], [100, 19, 201]]])
        self.assertIsNone(trailers.restore(self.part(), {'roof_0': existing}, Field()))
        self.assertIsNone(trailers.restore(self.part(), {}, None))

    def test_collision_and_dsm_mismatch(self):
        existing = np.array([[[96, 17, 200], [97, 18, 200], [96, 18, 201]]])
        self.assertIsNone(trailers.restore(self.part(), {'wall_0': existing}, Field()))

        class BadField(Field):
            def sample(self, east, south, *, raw=False):
                return np.full_like(east, 30.)

        self.assertIsNone(trailers.restore(self.part(), {}, BadField()))


if __name__ == '__main__':
    unittest.main()

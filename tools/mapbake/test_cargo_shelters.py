import unittest
import numpy as np
import cargo_shelters as cargo


class Field:
    def sample(self, east, south, *, raw=False):
        return np.full_like(east, 15.45 if raw else 10.)


def part():
    return {'name': 'Heaven_Trailer_01', 'transform': [1, 0, 0, 1, 100, 200],
            'origin_height_m': 10.,
            'local_bounds_m': [-3.02, -9.02, -.02, 3.02, 11.47, 5.45]}


class CargoTests(unittest.TestCase):
    def test_supported_shell_and_opening(self):
        result = cargo.restore(part(), {}, Field())
        self.assertIsNotNone(result)
        self.assertEqual({'roof_0', 'wall_0'}, set(result))
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                           faces[:, 2]-faces[:, 0]), axis=1) > 0))
        roof = result['roof_0']
        self.assertAlmostEqual(15.45, float(roof[:, :, 1].max()), places=4)
        # The surveyed opening at local x -1..1, z 6..8 stays empty.
        self.assertFalse(np.any((roof[:, :, 0].min(1) < 100) &
                                (roof[:, :, 0].max(1) > 100) &
                                (roof[:, :, 2].min(1) < 207) &
                                (roof[:, :, 2].max(1) > 207)))

    def test_reject_uncertain_placements(self):
        other = part(); other['name'] = 'Heaven_Trailer_02'
        self.assertIsNone(cargo.restore(other, {}, Field()))
        scaled = part(); scaled['transform'][0] = 1.1
        self.assertIsNone(cargo.restore(scaled, {}, Field()))
        changed = part(); changed['local_bounds_m'][5] = 8
        self.assertIsNone(cargo.restore(changed, {}, Field()))
        self.assertIsNone(cargo.restore(part(), {}, None))
        class WrongHeight(Field):
            def sample(self, east, south, *, raw=False):
                return np.full_like(east, 30.)
        self.assertIsNone(cargo.restore(part(), {}, WrongHeight()))
        wall = np.array([[[100, 12, 200], [101, 13, 200], [100, 13, 201]]])
        self.assertIsNone(cargo.restore(part(), {'wall_0': wall}, Field()))
        self.assertIsNone(cargo.restore(part(), {'rock_0': wall}, Field()))
        self.assertIsNone(cargo.restore(part(), {'unclassified_0': wall}, Field()))

    def test_registration(self):
        self.assertEqual({'haven', 'deston', 'miramar'}, set(cargo.MAPS))

    def test_supports_meet_roof_and_ground(self):
        class SlopingField(Field):
            def sample(self, east, south, *, raw=False):
                if raw:
                    return np.full_like(east, 15.45)
                return 10 + .01 * (east - 100) + .01 * (south - 200)

        result = cargo.restore(part(), {}, SlopingField())
        roof_bottom = result['roof_0'][:, :, 1].min()
        supports = result['wall_0'].reshape(4, 12, 3, 3)
        points = [(-2.6, -8.6), (-2.6, 8.6), (2.6, -8.6), (2.6, 8.6)]
        for faces, (x, z) in zip(supports, points):
            self.assertAlmostEqual(float(roof_bottom), float(faces[:, :, 1].max()), places=5)
            self.assertAlmostEqual(9.9 + .01*x + .01*z, float(faces[:, :, 1].min()), places=5)


if __name__ == '__main__':
    unittest.main()

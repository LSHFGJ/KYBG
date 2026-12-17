import unittest

import numpy as np

import garage_frames as garage


def pair():
    transform = [.174, -.985, .985, .174, 6087.49, 1540.46]
    bounds = [[-6.07, -6.82, .01, 6.07, 6.46, 5.07],
              [-6.23, -6.65, 2.36, 6.21, 6.32, 5.1]]
    return [{'name': f'SM_NE_GarageCFrame_0{i+1 if i == 0 else 4}',
             'transform': transform[:], 'origin_height_m': 5.93,
             'local_bounds_m': bounds[i]} for i in range(2)]


class Field:
    def sample(self, east, south, *, raw=False):
        return np.full(np.asarray(east).shape, 11.0 if raw else 5.83)


class BadField(Field):
    def sample(self, east, south, *, raw=False):
        return np.full(np.asarray(east).shape, 14.0 if raw else 5.83)


class GarageTest(unittest.TestCase):
    def test_open_frame_and_duplicate(self):
        parts = pair()
        result = garage.restore(parts, {}, Field())
        self.assertIsNotNone(result)
        faces = np.concatenate(list(result.values()))
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        local = (faces - [6087.49, 5.93, 1540.46]) @ np.linalg.inv(
            garage.Mesh(parts[0]).basis)
        self.assertGreater(np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0],
                                                   faces[:, 2] - faces[:, 0]), axis=1).min(), 0)
        self.assertAlmostEqual(-.1, local[:, :, 1].min(), delta=.001)
        self.assertAlmostEqual(5.07, local[:, :, 1].max(), delta=.001)
        self.assertIsNone(garage.restore(parts, result, Field()))
        chunks = [local[i:i+12] for i in range(0, len(local), 12)]
        limits = [(c.min(axis=(0, 1)), c.max(axis=(0, 1))) for c in chunks]
        connected = {0}
        while True:
            extended = connected | {j for i in connected for j in range(len(chunks))
                if np.all(limits[i][1] + .002 >= limits[j][0]) and
                   np.all(limits[j][1] + .002 >= limits[i][0])}
            if extended == connected:
                break
            connected = extended
        self.assertEqual(len(chunks), len(connected))
        for post in chunks[:4]:
            self.assertAlmostEqual(-.1, post[:, :, 1].min(), delta=.001)
            self.assertAlmostEqual(4.98, post[:, :, 1].max(), delta=.001)
        self.assertGreater(local[-12:, :, 1].min(), 4.96)

    def test_reject_mixed_offset_and_invalid(self):
        parts = pair()
        for replacement in ('SM_NE_GarageCFrame_03', 'SM_NE_GarageCFrame_02'):
            mixed = pair()
            mixed[1]['name'] = replacement
            self.assertIsNone(garage.restore(mixed, {}, None))
        parts[1]['origin_height_m'] += .5
        self.assertIsNone(garage.restore(parts, {}, None))
        parts = pair()
        parts[1]['transform'][0] = 2
        self.assertIsNone(garage.restore(parts, {}, None))
        self.assertIsNone(garage.restore(pair(), {}, None))
        self.assertIsNone(garage.restore(pair(), {}, BadField()))

    def test_collision_rejected(self):
        p = pair()
        triangle = garage.Mesh(p[0]).world([[-3, 1, -6.7], [-2.8, 1, -6.7], [-3, 1.2, -6.6]])
        self.assertIsNone(garage.restore(p, {'wall_0': triangle[None]}, Field()))


if __name__ == '__main__':
    unittest.main()

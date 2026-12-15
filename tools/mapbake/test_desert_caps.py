import unittest

import numpy as np

import desert_caps as caps


def shed():
    return {'name': caps.SHED, 'transform': [1, 0, 0, 1, 10, 20],
            'origin_height_m': 3.34, 'local_bounds_m': caps.BOUNDS[:],
            'roof_facets': [{'outlines': [[(10, 20), (13, 20), (13, 22),
                                          (12, 22), (12, 23.2), (11, 23.2),
                                          (11, 22), (10, 22), (10, 20)]]}]}


class DesertCapsTest(unittest.TestCase):
    def test_projection_and_height(self):
        faces = caps.shed_cap(shed())['roof_0']
        self.assertAlmostEqual(7.68, float(faces[:, :, 1].max()), places=2)
        top = faces[np.all(np.isclose(faces[:, :, 1], 7.68), axis=1)]
        cross = np.cross(top[:, 1] - top[:, 0], top[:, 2] - top[:, 0])
        self.assertAlmostEqual(7.2, float(np.abs(cross[:, 1]).sum() / 2), places=4)
        self.assertTrue(np.isfinite(faces).all())

    def test_existing_roof_is_preserved_and_missing_wall_skipped(self):
        p = shed()
        wall = np.array([[[10, 3.34, 20], [10, 7.68, 20], [11, 7.68, 20]]], dtype='<f4')
        old = {'wall_0': wall}
        field = Ground(3.34)
        result = caps.build([p], old, field)
        self.assertIs(result['wall_0'], wall)
        self.assertIn('roof_0', result)
        self.assertIsNone(caps.build([p], {**old, 'roof_1': wall}, None))
        self.assertIsNone(caps.build([p], {}, None))
        self.assertIsNone(caps.build([p, p], old, None))

    def test_rejects_displaced_walls_and_buried_roof(self):
        p = shed()
        wall = np.array([[[10, 3.34, 20], [10, 7.68, 20], [11, 7.68, 20]]], dtype='<f4')
        displaced = wall.copy()
        displaced[:, :, 1] += 4.53
        self.assertIsNone(caps.build([p], {'wall_0': displaced}, Ground(8.49)))
        self.assertIsNone(caps.build([p], {'wall_0': wall}, Ground(8.49)))
        self.assertIsNone(caps.build([p], {'wall_0': wall}, None))

    def test_invalid_or_other_models_skipped(self):
        p = shed()
        self.assertFalse(caps.matches('miramar', [p]))
        p['name'] = 'Summerland_Building_Shack_01'
        self.assertIsNone(caps.shed_cap(p))
        p = shed()
        p['local_bounds_m'][5] = 8
        self.assertIsNone(caps.shed_cap(p))
        p = shed()
        p['roof_facets'] = []
        self.assertIsNone(caps.shed_cap(p))


class Ground:
    def __init__(self, height):
        self.height = height

    def sample(self, east, south, *, raw=False):
        return self.height


if __name__ == '__main__':
    unittest.main()

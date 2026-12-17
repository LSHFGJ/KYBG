import unittest
import numpy as np
import hangar_roofs as roofs


def part():
    return {'name': 'Ex_Roof01_under', 'transform': [-.118, .993, -.993, -.118, 3655.45, 2858.35],
            'origin_height_m': 70.49, 'local_bounds_m': [-3.53, -2.03, -3.36, 3.53, 2.03, 3.2],
            'roof_facets': [{'outlines': [[(3657.88233, 2855.08425), (3653.85075, 2854.60517),
                                             (3653.01767, 2861.61575), (3657.04925, 2862.09483),
                                             (3657.88233, 2855.08425)]]}]}


class Field:
    def __init__(self, height=71.0):
        self.height = height

    def sample(self, east, south):
        return self.height


class RoofTest(unittest.TestCase):
    def test_missing_roof_and_supports(self):
        result = roofs.build([part()], {}, Field())
        faces = result['roof_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertAlmostEqual(73.69, float(faces[:, :, 1].max()), places=2)
        self.assertEqual(48, len(result['wall_0']))
        self.assertAlmostEqual(71.0, float(result['wall_0'][:, :, 1].min()), places=2)
        for layer in result.values():
            area = np.linalg.norm(np.cross(layer[:, 1] - layer[:, 0], layer[:, 2] - layer[:, 0]), axis=1)
            self.assertTrue(np.all(area > 0))

    def test_ambiguous_groups_and_invalid_support_are_untouched(self):
        p = part()
        self.assertFalse(roofs.matches('erangel', [p]))
        self.assertFalse(roofs.matches('miramar', [p, p]))
        self.assertIsNone(roofs.build([p], {'wall_0': np.ones((1, 3, 3))}, Field()))
        self.assertIsNone(roofs.build([p], {}, Field(60)))
        self.assertIsNone(roofs.build([p], {}, Field(74)))
        self.assertIsNone(roofs.build([p], {}, None))
        p['roof_facets'] = []
        self.assertIsNone(roofs.build([p], {}, Field()))


if __name__ == '__main__':
    unittest.main()

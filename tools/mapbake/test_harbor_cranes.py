import unittest

import numpy as np

import harbor_cranes


class HarborCraneTests(unittest.TestCase):
    def part(self, transform=None):
        return dict(name="SM_VK_Crane_01", transform=transform or [1, 0, 0, 1, 5170.55, 5691.26],
                    origin_height_m=18.07, vertical_bounds_m=[18.09, 27.21],
                    local_bounds_m=[-2.1, -3.2, .02, 2.94, 15.48, 9.14])

    def test_scope_and_mixed_family(self):
        part = self.part()
        self.assertTrue(harbor_cranes.matches("rondo", [part]))
        self.assertTrue(harbor_cranes.matches("vikendi", [part]))
        self.assertFalse(harbor_cranes.matches("erangel", [part]))
        self.assertFalse(harbor_cranes.matches("rondo", [part, part]))
        self.assertFalse(harbor_cranes.matches("rondo", [part, {"name": "other", "transform": part["transform"]}]))
        self.assertFalse(harbor_cranes.matches("rondo", [self.part([2, 0, 0, 2, 0, 0])]))
        self.assertFalse(harbor_cranes.matches("rondo", [self.part([1, 0, 0, -1, 0, 0])]))

    def test_geometry_preserves_rotation_height_and_open_space(self):
        part = self.part()
        result = harbor_cranes.build([part], {"slab_0": np.ones((1, 3, 3))}, None)
        self.assertIsNotNone(result)
        self.assertNotIn("slab_0", result)
        faces = np.concatenate(list(result.values()))
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertTrue(np.isfinite(faces).all())
        self.assertGreater(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1).min(), 1e-6)
        self.assertGreaterEqual(faces[:, :, 1].min(), 18.09 - .001)
        self.assertLessEqual(faces[:, :, 1].max(), 27.21 + .001)
        rotated = self.part([0, 1, -1, 0, 100, 200])
        rotated["origin_height_m"] = 18.07
        other = np.concatenate(list(harbor_cranes.build([rotated], {}, None).values()))
        expected = faces.copy()
        expected[:, :, 0] = 100 - (faces[:, :, 2] - 5691.26)
        expected[:, :, 2] = 200 + (faces[:, :, 0] - 5170.55)
        expected_points = expected.reshape(-1, 3)
        actual_points = other.reshape(-1, 3)
        for point in expected_points:
            self.assertLess(np.linalg.norm(actual_points - point, axis=1).min(), .001)
        # The underside of the long jib is open for passage.
        local = faces - [5170.55, 18.07, 5691.26]
        for face in local:
            for a, b in zip(face, np.roll(face, -1, axis=0)):
                if (a[2]-8)*(b[2]-8) < 0:
                    t = (8-a[2]) / (b[2]-a[2])
                    self.assertGreater(a[1] + t*(b[1]-a[1]), 2.5)

    def test_feet_reach_ground_and_do_not_extend_when_already_buried(self):
        class Ground:
            def sample(self, x, z):
                return 17.0 if x < 5170.55 else 18.5

        part = self.part()
        result = harbor_cranes.build([part], {}, Ground())
        faces = result['wall_0']
        vertices = faces.reshape(-1, 3)
        left = vertices[vertices[:, 0] < 5170.2]
        right = vertices[vertices[:, 0] > 5171.1]
        self.assertLessEqual(left[:, 1].min(), 17.0)
        self.assertGreaterEqual(right[:, 1].min(), 18.26)
        self.assertGreaterEqual(left[:, 1].min(), 16.9)

    def test_unknown_or_excessively_deep_ground_stays_unchanged(self):
        class Ground:
            def __init__(self, height):
                self.height = height

            def sample(self, x, z):
                return self.height

        self.assertIsNone(harbor_cranes.build([self.part()], {}, Ground(float('nan'))))
        self.assertIsNone(harbor_cranes.build([self.part()], {}, Ground(16.0)))

    def test_both_jib_levels_connect_to_both_rear_columns(self):
        class Recorder:
            def __init__(self):
                self.beams = []

            def beam(self, a, b, width):
                self.beams.append((np.array(a), np.array(b), width))

        mesh = Recorder()
        harbor_cranes._mast(mesh, [.2]*4)
        harbor_cranes._jib(mesh)
        for y in (7.5, 8.7):
            # Crossbar reaches the jib and side rails at both x positions.
            crossbars = [(a, b) for a, b, _ in mesh.beams
                         if np.allclose(a, [-.45, y, 2.5]) and
                         np.allclose(b, [.65, y, 2.5])]
            self.assertTrue(crossbars, f"missing crossbar at {y}")
            for x in (-.45, .65):
                rails = [(a, b) for a, b, _ in mesh.beams
                         if np.allclose(a, [x, y, 2.5]) and
                         np.allclose(b, [x, y, 2.8])]
                self.assertTrue(rails, f"missing rail at {x}, {y}")

    def test_unexpected_bounds_and_groups_stay_unchanged(self):
        part = self.part()
        part['local_bounds_m'] = [0, 0, 0, 1, 1, 1]
        self.assertIsNone(harbor_cranes.build([part], {}, None))
        self.assertIsNone(harbor_cranes.build([self.part(), self.part()], {}, None))


if __name__ == '__main__':
    unittest.main()

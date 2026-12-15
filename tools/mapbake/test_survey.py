import unittest
import numpy as np

from survey import heights, absent, check_roof
from snow_spans import clear_rocks
from forms import Mesh


class SurveyTests(unittest.TestCase):
    def test_rock_relief_is_only_lowered_inside_the_deck(self):
        part = dict(transform=(0, 1, -1, 0, 0, 0), origin_height_m=0)
        mesh = Mesh(part)
        mesh.box((-19, 1, -3), (19, 1.6, 3), role="deck")
        rock = np.array([[[-12, 6, -10], [0, 6, 10], [12, 6, -10]]], dtype="<f4")
        faces = clear_rocks(rock, mesh.faces("deck_0"))
        inside, outside = heights(faces, np.array([[0, 0], [5, -8]]))
        self.assertLessEqual(inside, 1.)
        self.assertEqual(6, outside)

    def test_measure_finite_triangle_not_infinite_plane(self):
        face = np.array([[[0, 2, 0], [4, 6, 0], [0, 2, 4]]], dtype=float)
        points = np.array([[1, 1], [3, 3], [2, 2]])
        values = heights(face, points)
        self.assertEqual(3, values[0])
        self.assertEqual(-np.inf, values[1])
        self.assertEqual(4, values[2])

    def test_blocked_or_duplicate_boards_are_not_restored(self):
        face = np.array([[[0, 5, 0], [8, 5, 0], [0, 5, 8]]], dtype=float)
        points = np.array([[1, 1], [2, 1]])
        self.assertFalse(absent({"deck_0": face}, points, 5))
        self.assertTrue(absent({"roof_0": face}, points, 2))
        self.assertFalse(absent({"wall_0": face}, points, 5.1))

    def test_sampled_roof_can_be_missing_or_several_floors_too_high(self):
        self.assertIsNone(check_roof(np.array([8, 8, 9, 7, 9]), 9))
        self.assertIn("above", check_roof(np.array([13, 15, 19, 16, 15]), 9))
        self.assertIn("No roof", check_roof(np.full(5, -np.inf), 9))
        self.assertIsNone(check_roof(np.array([8, 8, 18, 8, 8]), 9))

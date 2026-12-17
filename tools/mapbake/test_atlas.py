import unittest
import numpy as np

from rebuild import classify, extras
from snapshot import review
from pitched import pitch, PROFILES, SHORT_HALL
from publish import stable_faces


def part(name):
    return {"name": name, "transform": (1, 0, 0, 1, 0, 0), "origin_height_m": 0}


class SiteRulesTests(unittest.TestCase):
    def test_basement_does_not_set_the_roof_boundary(self):
        roof = np.array([[[-9, 7, -12], [-9, 7, 0], [24, 7, 0]]], dtype="<f4")
        profile = PROFILES[SHORT_HALL]
        revised = pitch(part(SHORT_HALL), {"roof_0": roof}, profile.section, rise=profile.rise)
        points = revised["roof_0"].reshape(-1, 3)
        self.assertAlmostEqual(9.1, float(points[:, 0].max()), places=4)
        self.assertAlmostEqual(-9.46, float(points[:, 2].min()), places=4)

    def test_only_unrepresentable_overview_slivers_are_filtered(self):
        narrow = [[0., 0., 0.], [.00001, 0., 0.], [0., 1., 0.]]
        sturdy = [[0., 0., 0.], [2., 0., 0.], [0., 1., 0.]]
        faces = np.array([narrow, sturdy], dtype="<f4")
        kept = stable_faces(faces, np.array([4096., 0., 4096.]))
        np.testing.assert_array_equal([sturdy], kept)
        np.testing.assert_array_equal(faces, stable_faces(faces, np.zeros(3)))

    def test_templates_cannot_leak_across_maps(self):
        span = [part("SM_Baltic_Bridge_02_D")]
        self.assertEqual("road", classify(span, slug="erangel"))
        self.assertIsNone(review(span, has_deck=False, slug="paramo")["proposal"])
        self.assertEqual("jungle_span", classify([part("SavageBridge01a")], slug="sanhok"))
        self.assertIsNone(classify([part("SavageBridge01a")], slug="miramar"))

    def test_grouped_support_is_never_duplicated(self):
        pier = dict(part("SavageBridgeSupport"), key="a")
        self.assertEqual([pier], extras("sanhok", [pier], []))
        self.assertFalse(extras("sanhok", [pier], [["a"]]))
        self.assertFalse(extras("miramar", [pier], []))

    def test_pitch_preserves_the_ridge_floor_and_door(self):
        # Ridge along x, 8 m wide, 6 m high.
        roof = np.array([[[-2, 6, -4], [-2, 6, 4], [2, 6, 4]]], dtype="<f4")
        wall = np.array([[[-2, 0, -4], [-2, 6, -4], [-2, 6, 4]],
                         [[2, 0, -4], [2, 2, -4], [1, 2, -4]]], dtype="<f4")
        old = {"roof_1": roof, "wall_1": wall, "slab_0": roof - [0, 6, 0]}
        new = pitch(part("sample"), old, (1, -4, 0, 4), rise=2)
        self.assertEqual(6, new["roof_1"][:, :, 1].max())
        self.assertEqual(4, new["roof_1"][:, :, 1].min())
        self.assertTrue(np.any(new["roof_1"][:, :, 2] == 0))
        self.assertIs(old["slab_0"], new["slab_0"])
        self.assertTrue(any(np.array_equal(t, wall[1]) for t in new["wall_1"]))
        self.assertEqual(6, old["roof_1"][:, :, 1].min())

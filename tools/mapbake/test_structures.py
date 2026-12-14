import unittest

import numpy as np

from bridges import BROKEN, DAMAGED_DECK, bridge
from buildings import HALLS, rebuild_hall
from forms import Mesh


def fixture(name, bounds):
    return dict(name=name, local_bounds_m=bounds, origin_height_m=10,
                transform=[0, 1, -1, 0, 300, 50])


class StructureTests(unittest.TestCase):
    def test_truss_keeps_the_road_open(self):
        part = fixture("New_Baltic_Bridge_03_B_SZ", [-17, 0, .65, 17, 66, 34])
        mesh = Mesh(part)
        self.assertTrue(bridge(part, mesh))
        deck = mesh.faces("deck_0")
        self.assertAlmostEqual(13.3, float(deck[:, :, 1].max()), places=4)
        self.assertEqual(234, deck[:, :, 0].min())
        self.assertEqual(300, deck[:, :, 0].max())
        walls = mesh.faces("wall_0")
        self.assertGreater(walls[:, :, 1].max(), 43)
        center = walls.mean(axis=1)
        self.assertFalse(np.any((abs(center[:, 2] - 50) < 9) &
                                (center[:, 1] > 13.4) & (center[:, 1] < 19)))
        self.assertFalse(len(mesh.faces("roof_0")))

    def test_bridge_does_not_infer_decks_from_railings(self):
        part = fixture("SM_Baltic_Bridge_Railling_Middle_SZ", [-1, 0, 0, 1, 2, 1])
        mesh = Mesh(part)
        self.assertFalse(bridge(part, mesh))
        self.assertFalse(mesh.layers)

    def test_damaged_span_uses_the_profile_instead_of_filling_the_gap(self):
        part = fixture(BROKEN, [-32, 0, 0, 17, 67, 19.13])
        mesh = Mesh(part)
        self.assertTrue(bridge(part, mesh))
        self.assertFalse(len(mesh.faces("deck_0")))
        deck = fixture(DAMAGED_DECK, [-16, 0, -3, 16, 67, 3.28])
        # World-space L with a cutout at the northwest corner.
        deck["outlines"] = [[(250, 50), (270, 50), (270, 30), (300, 30), (300, 65), (250, 65)]]
        self.assertTrue(bridge(deck, mesh))
        faces = mesh.faces("deck_0")
        self.assertGreater(len(faces), 0)
        centers = faces.mean(axis=1)
        self.assertFalse(np.any((centers[:, 0] < 270) & (centers[:, 2] < 50)))

    def test_short_spans_have_a_deck_above_the_piers(self):
        part = fixture("SM_Baltic_Bridge_01_A", [-3, -7, 24, 77, 7, 25])
        mesh = Mesh(part)
        self.assertTrue(bridge(part, mesh))
        self.assertAlmostEqual(35, float(mesh.faces("deck_0")[:, :, 1].max()))
        self.assertLess(mesh.faces("wall_0")[:, :, 1].min(), 15)

    def test_stairs_join_the_two_walkway_heights(self):
        part = fixture("SM_Baltic_Bridge_Stair_A", [-5, -.3, -3.68, 0, 5.73, 1.0])
        mesh = Mesh(part)
        self.assertTrue(bridge(part, mesh))
        y = mesh.faces("stair_0")[:, :, 1]
        self.assertAlmostEqual(10, float(y.max()))
        self.assertLess(y.min(), 6.4)

    def test_shed_keeps_observed_side_openings(self):
        part = fixture("SM_Baltic_HS_WareHouse_01", [-15, -10, -1, 16, 10, 11])
        part["sections"] = [dict(segments=[[290.25, 35, 290.25, 45], [290.25, 54, 290.25, 66]])]
        mesh = Mesh(part)
        rebuild_hall(part, mesh)
        faces = mesh.faces("wall_0")
        spans_door = (faces[:, :, 2].min(axis=1) < 50) & (faces[:, :, 2].max(axis=1) > 50)
        over_door = faces[spans_door & (faces[:, :, 0] < 291).all(axis=1)]
        self.assertGreater(len(over_door), 0)
        header = part["origin_height_m"] + HALLS[part["name"]].head
        self.assertAlmostEqual(header, float(over_door[:, :, 1].min()), places=4)

    def test_warehouse_has_one_floor_and_two_roof_slopes(self):
        part = fixture("SM_Baltic_HS_WareHouse_01", [-15, -10, -1, 16, 10, 11])
        mesh = Mesh(part)
        rebuild_hall(part, mesh)
        roofs = mesh.faces("roof_0")
        self.assertAlmostEqual(21, float(roofs[:, :, 1].max()))
        self.assertLess(roofs[:, :, 1].min(), 18)
        self.assertNotIn("slab_1", mesh.layers)
        self.assertIn("slab_0", mesh.layers)
        self.assertGreater(len(np.unique(roofs[:, :, 1])), 2)

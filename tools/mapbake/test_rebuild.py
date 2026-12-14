import unittest

import numpy as np

from rebuild import changes, identify, summarize


class RebuildTests(unittest.TestCase):
    def test_unknown_part_keeps_a_mixed_group(self):
        names = {"SM_Baltic_Bridge_01_A", "Residential_01"}
        self.assertIsNone(identify(names, near_port=False))
        names = {"SM_Baltic_Bridge_01_A", "SM_Baltic_Bridge_NewPart"}
        self.assertIsNone(identify(names, near_port=False))

    def test_select_models_outside_the_reference_tile(self):
        self.assertEqual("road", identify({"SM_Baltic_Bridge_02_D"}, near_port=False))
        self.assertIsNone(identify({"SM_Baltic_HS_WareHouse_01"}, near_port=False))
        self.assertEqual("warehouse", identify({"SM_Baltic_HS_WareHouse_01"}, near_port=True))

    def test_do_not_replace_a_stale_layer(self):
        current = {"wall_0": np.zeros((1, 3, 3), dtype=np.float32)}
        old = {"wall_0": np.ones((1, 3, 3), dtype=np.float32)}
        with self.assertRaisesRegex(ValueError, "wall_0"):
            changes(current, old, {})

    def test_remove_old_slab_but_preserve_terrain(self):
        slab = np.ones((1, 3, 3), dtype=np.float32)
        current = {"Ground": slab, "slab_8": slab}
        result = changes(current, {"slab_8": slab}, {"deck_0": slab})
        self.assertEqual({"slab_8", "deck_0"}, set(result))
        self.assertFalse(len(result["slab_8"]))

    def test_audit_distinguishes_vertical_sheets_from_walkable_spans(self):
        wall = np.array([[[0., 0., 0.], [0., 4., 0.], [0., 0., 2.]]])
        deck = np.array([[[0., 0., 0.], [0., 0., 2.], [2., 0., 0.]]])
        self.assertEqual(0, summarize({"deck_0": wall})["deck_area_m2"])
        self.assertEqual(2, summarize({"deck_0": deck})["deck_area_m2"])

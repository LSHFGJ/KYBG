import unittest

import numpy as np

from floor_labels import realign


class LabelTests(unittest.TestCase):
    def test_shed_keeps_the_roof_on_the_remaining_ground_floor(self):
        old = {k: v for k, v in self.old.items() if k.endswith(("_0", "_1"))}
        old["roof_1"] = self.old["roof_3"]
        fresh = {k: v for k, v in old.items() if k != "slab_1"}
        result = realign("baltic_floor", old, fresh)
        self.assertIs(old["roof_1"], result["roof_0"])
        self.assertEqual(2, len(result["wall_0"]))

    def test_two_spurious_factory_floors_use_one_remaining_storey(self):
        levels = ("wall_2", "wall_3", "wall_4", "roof_4", "slab_2", "slab_3", "slab_4")
        old = {k: np.full((1, 3, 3), i) for i, k in enumerate(levels)}
        fresh = {k: v for k, v in old.items() if k not in ("slab_3", "slab_4")}
        fixed = realign("beam_floor", old, fresh)
        self.assertEqual({"wall_2", "roof_2", "slab_2"}, fixed.keys())
        np.testing.assert_array_equal(old["roof_4"], fixed["roof_2"])
        self.assertEqual(3, len(fixed["wall_2"]))

    def setUp(self):
        self.old = {k: np.full((1, 3, 3), i, dtype="<f4") for i, k in enumerate(
            ["wall_0", "slab_0", "slab_1", "wall_1", "slab_2", "wall_2",
             "slab_3", "wall_3", "roof_3", "stair_2", "slab_-1", "balcony_3"])}

    def test_removed_steel_stack_level_no_longer_offsets_the_upper_floor(self):
        fresh = {k: v for k, v in self.old.items() if k != "slab_2"}
        fixed = realign("warehouse_floor", self.old, fresh)
        self.assertNotIn("slab_3", fixed)
        self.assertNotIn("wall_3", fixed)
        for role in ("slab", "wall", "roof", "balcony"):
            self.assertIs(self.old[role + "_3"], fixed[role + "_2"])
        self.assertIs(self.old["stair_2"], fixed["stair_1"])
        self.assertIs(self.old["slab_-1"], fixed["slab_-1"])
        np.testing.assert_array_equal(fixed["wall_1"], np.concatenate(
            [self.old["wall_1"], self.old["wall_2"]]))

    def test_two_removed_plates_merge_upper_wall_bands_into_last_real_level(self):
        fresh = {k: v for k, v in self.old.items() if k not in {"slab_2", "slab_3"}}
        fixed = realign("desert_floor", self.old, fresh)
        self.assertEqual(3, len(fixed["wall_1"]))
        self.assertIs(self.old["roof_3"], fixed["roof_1"])
        self.assertEqual({"slab_-1", "slab_0", "slab_1"},
                         {name for name in fixed if name.startswith("slab_")})

    def test_retained_steel_stack_belongs_to_the_ground_floor(self):
        old = {k: v for k, v in self.old.items() if k.endswith(("_0", "_1"))}
        insert = old["slab_1"] + 5.
        fixed = realign("tenement_floor", old, {**old, "slab_1": insert})
        self.assertEqual({"wall_0", "slab_0"}, set(fixed))
        np.testing.assert_array_equal(fixed["slab_0"][-1:], insert)

    def test_unrelated_group_and_partial_floor_stay_numbered(self):
        reduced = {**self.old, "slab_1": self.old["slab_1"] + .1}
        self.assertIs(reduced, realign("adjacent_floor", self.old, reduced))
        self.assertIs(reduced, realign("shelf_floor", self.old, reduced))
        self.assertIs(self.old, realign("tenement_floor", self.old, self.old))

import unittest
from unittest.mock import patch

import numpy as np

from house_groups import Plan
from rebuild import _modified, changes, identify, summarize
from rules import replacement, special


class RebuildTests(unittest.TestCase):
    def test_surveyed_industrial_layouts_are_exclusive_to_their_maps(self):
        from test_coil_plates import fixture as lumber
        from test_ship_platforms import fixture as shipyard

        for slug, kind, fixture in [('deston', 'coil_plate', lumber),
                                    ('taego', 'ship_platform', shipyard)]:
            parts, old = fixture()
            self.assertEqual(special(slug, parts), kind)
            self.assertIsNone(special('paramo', parts))
            repaired = replacement(kind, parts, old, field=None, fallback=self.fail)
            self.assertIsNotNone(repaired)
            np.testing.assert_array_equal(repaired['slab_0'], old['slab_0'])

    def test_standalone_quay_cranes_are_separate_from_the_lighthouse(self):
        import quay_cranes
        base, top, *_ = quay_cranes.PAIRS[0]
        parts = [dict(name=quay_cranes.BASE, transform=base),
                 dict(name=quay_cranes.TOP, transform=top)]
        self.assertEqual("quay_crane", special("taego", parts))
        self.assertIsNone(special("taego", [*parts, dict(name="unrelated")]))

    def test_palace_roof_checks_the_whole_tile_for_existing_coverage(self):
        from test_tile_roofs import fixture
        parts, old = fixture()
        kind = special("taego", parts)
        self.assertEqual("palace_roof", kind)
        result = replacement(kind, parts, old, field=None, fallback=None, existing=old)
        self.assertIn("roof_0", result)
        self.assertIsNone(replacement(kind, parts, old, field=None, fallback=None,
                                      existing=result))

    @patch("rebuild.classify", return_value="seawall")
    @patch("rebuild.replacement")
    @patch("rebuild._faces")
    def test_group_replacement_keeps_separately_placed_access(self, faces, replacement, _):
        group = dict(id="pier", keys=["dock"], parts=[dict(key="dock", name="Seawall")])
        nodes = [dict(group="pier", role=role, audit=dict(source=uid))
                 for role, uid in [("stair", "next_tile/stairs"), ("balcony", "platform")]]
        triangles = np.array([[[0., 0., 0.], [0., 0., 2.], [2., 0., 0.]]], dtype="<f4")
        faces.return_value = {"stair_0": triangles, "balcony_1": triangles+1}
        replacement.return_value = {"deck_0": triangles+2}
        edits = _modified(dict(nodes=nodes), ([group], None), [], slug="karakin")
        for layer, original in faces.return_value.items():
            np.testing.assert_array_equal(edits[2][layer], [original])
            np.testing.assert_array_equal(edits[3][0][1][layer], original)
        self.assertEqual(["deck_0"], list(replacement.return_value))

    @patch("rebuild._faces", return_value={})
    @patch("bungalow_wings.build")
    def test_paired_wings_require_every_scheduled_group(self, build, _faces):
        group = dict(id="right", parts=[dict(key="panel", name="sheet")])
        plan = Plan(approved={frozenset(["panel"]): "bungalow_wing"})
        body = dict(nodes=[])
        build.return_value = {"roof_0": np.ones((2, 3, 3), dtype="<f4")}
        result = _modified(body, ([group], None), [], slug="sanhok", plan=plan)
        self.assertEqual({"right"}, result[0])
        self.assertEqual("bungalow_wing", result[1][0]["kind"])
        with self.assertRaisesRegex(ValueError, "scheduled"):
            _modified(body, ([], None), [], slug="sanhok", plan=plan)
        build.return_value = None
        with self.assertRaisesRegex(ValueError, "scheduled"):
            _modified(body, ([group], None), [], slug="sanhok", plan=plan)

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

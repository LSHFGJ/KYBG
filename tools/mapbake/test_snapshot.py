import unittest

from snapshot import families, review, tile_name


class SnapshotTests(unittest.TestCase):
    def test_placement_bounds_are_available_before_geometry_is_built(self):
        # A roof or tarp must be checked for intersection during scheduling.
        bbox = [-3, -1, 0, 3, 1, 2]
        models = {"1": {"name": "Shed", "bbox": bbox}}
        job = {"instances": [("a", ["1", 1, 0, 0, 1, 30, 40, 5])], "families": [["a"]]}
        (compact, _), = families(job, models, "paramo")
        self.assertEqual(bbox, compact[0].get("local_bounds_m"))
        self.assertEqual(5, compact[0]["origin_height_m"])

    def test_scan_and_rebuild_agree_on_vertical_placement_of_cargo(self):
        from test_coil_plates import fixture

        parts, _ = fixture()
        models = {p["name"]: {"name": p["name"]} for p in parts}
        rows = [(str(i), [p["name"], *p["transform"], p["origin_height_m"]])
                for i, p in enumerate(parts)]
        job = {"instances": rows, "families": [[key for key, _ in rows]]}
        (compact, _), = families(job, models, "deston")
        self.assertEqual(review(compact, has_deck=False, slug="deston")["proposal"], "coil_plate")
        rows[1][1][7] += 3
        (moved, _), = families(job, models, "deston")
        self.assertFalse((review(moved, has_deck=False, slug="deston") or {}).get("proposal"))

    def test_unreviewed_templates_still_appear_in_the_audit(self):
        family = [{"name": "Other_Bridge_08", "transform": [1, 0, 0, 1, 55, 55]}]
        note = review(family, has_deck=False)
        self.assertIn("bridge_without_deck", note["checks"])
        self.assertIsNone(note["proposal"])

    def test_deck_on_tile_is_not_proof_of_a_missing_bridge(self):
        family = [{"name": "Other_Bridge_08", "transform": [1, 0, 0, 1, 55, 55]}]
        self.assertIsNone(review(family, has_deck=True))

    def test_bad_tile_rejected(self):
        for bad in ("..", "../0_1", "0_1/2", "1_a"):
            with self.assertRaises(ValueError):
                tile_name(bad)
        self.assertEqual("13_12", tile_name("13_12"))

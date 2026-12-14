import unittest

from snapshot import review, tile_name


class SnapshotTests(unittest.TestCase):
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

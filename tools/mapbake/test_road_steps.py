import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from shapely.geometry import box

from forms import prism
from road_steps import inspect_steps


def sample_map():
    jobs = {
        "1_1": {"decks": [list(box(0, 0, 10, 6).exterior.coords)]},
        "1_2": {"decks": [list(box(0, 6, 10, 12).exterior.coords)]},
        "3_3": {"decks": [list(box(18, 18, 25, 25).exterior.coords)]},
    }
    return SimpleNamespace(jobs=jobs)


def pair(left, right, *, name="deck_0"):
    return {"1_1": {"deck_0": prism(box(0, 0, 10, 6), bottom=left-.38, top=left)},
            "1_2": {name: prism(box(0, 6, 10, 12), bottom=right-.38, top=right)}}


def review(tiles, snapshot=None):
    with patch("road_steps._read", side_effect=lambda _, __, key: tiles[key]):
        return inspect_steps(snapshot or sample_map(), None)


class StepTests(unittest.TestCase):
    def test_platforms_with_a_shared_edge_are_compared_on_both_sides(self):
        data = review(pair(8.4, 28.8))
        self.assertEqual(3, data["rings"])
        self.assertEqual(1, data["checked"])
        row, = data["leads"]
        self.assertEqual("road step", row["kind"])
        self.assertEqual((5., 6.), (row["x"], row["z"]))
        self.assertEqual("review", row["status"])
        self.assertIn("20.4 m", row["reason"])
        self.assertIn("1_2", row["reason"])
        self.assertEqual([8.4, 28.8], row["levels_m"])
        self.assertIn("deck 8.4 m", row["reason"])
        self.assertEqual([], review(pair(8.4, 8.4))["leads"])

    def test_lane_to_bank_transition_and_missing_evidence(self):
        self.assertEqual([], review(pair(8.4, 8.45, name="Ground"))["leads"])
        gap, = review(pair(8.4, 2.1, name="Ground"))["leads"]
        self.assertIn("6.3 m", gap["reason"])
        self.assertIn("ground 2.1 m", gap["reason"])
        tiles = pair(8.4, 8.4)
        tiles["1_2"] = {}
        missing, = review(tiles)["leads"]
        self.assertEqual("context", missing["status"])
        self.assertEqual(0, review({"1_1": {}, "1_2": {}})["checked"])

    def test_partial_deck_evidence_has_a_mixed_label(self):
        tiles = pair(8.4, 2.1, name="Ground")
        tiles["1_2"]["deck_0"] = prism(box(0, 6, 3., 12), bottom=1.85, top=2.3)
        row, = review(tiles)["leads"]
        self.assertIn("deck and ground 2.1 m", row["reason"])

    def test_equivalent_source_endpoints_join_despite_roundoff(self):
        snap = sample_map()
        ring = snap.jobs["1_2"]["decks"][0]
        snap.jobs["1_2"]["decks"][0] = [(x, z+1e-10) for x, z in ring]
        self.assertEqual(1, review(pair(5., 12.), snap)["checked"])
        snap.jobs["1_2"]["decks"][0] = [(x, z+.015) for x, z in ring]
        self.assertEqual(0, review(pair(5., 12.), snap)["checked"])

    def test_neighbouring_sections_under_the_same_owner_are_not_combined(self):
        snap = sample_map()
        snap.jobs["1_1"]["decks"].extend(snap.jobs.pop("1_2")["decks"])
        tiles = pair(8.4, 28.8)
        tiles["1_1"]["deck_0"] = np.concatenate(
            [tiles["1_1"]["deck_0"], tiles["1_2"]["deck_0"]])
        self.assertEqual(1, len(review(tiles, snap)["leads"]))
        snap.jobs["1_1"]["decks"].append(snap.jobs["1_1"]["decks"][0])
        self.assertEqual(0, review(tiles, snap)["checked"])

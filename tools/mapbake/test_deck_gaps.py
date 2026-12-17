import unittest
from types import SimpleNamespace

import numpy as np
from highpoints import SurfaceIndex
from projections import _crossing_lead


def inspect(mask, sections, *, turns=0):
    footprint = np.rot90(mask, turns)
    field = SimpleNamespace(step=2., origin=(-10., 7.))
    batches = []
    for strip, height in sections:
        cells = np.flatnonzero(np.rot90(strip, turns))
        batches.append((cells, np.full(len(cells), height)))
    return _crossing_lead(np.nonzero(footprint), field, (5., 7.),
                          decks=SurfaceIndex(footprint.shape, batches))


class DeckGapTests(unittest.TestCase):
    def setUp(self):
        self.plan = np.ones((4, 20), dtype=bool)

    def test_middle_gap_survives_an_overpass_and_duplicate_panels(self):
        decks = self.plan.copy()
        decks[:, 7:10] = False
        cross = ~decks
        for turns in range(4):
            with self.subTest(turns=turns):
                lead = inspect(self.plan, [(decks, 7.), (cross, 13.), (decks, 5.5)], turns=turns)
                self.assertEqual("deck gap", lead["kind"])
                self.assertIn("6 m", lead["reason"])
                self.assertEqual("deck", lead["profile"]["mode"])
                self.assertEqual(12, lead["profile"]["cells"].count("x"))
                if turns == 0:
                    self.assertAlmostEqual(7., lead["x"])

    def test_partial_loss_at_one_end_and_coverage_from_another_tile(self):
        initial = self.plan.copy()
        initial[:, 16:] = False
        lead = inspect(self.plan, [(initial, 6.)])
        self.assertEqual("deck gap", lead["kind"])
        self.assertEqual(26., lead["x"])
        self.assertIsNone(inspect(self.plan, [(initial, 6.), (~initial, 6.8)]))

    def test_short_seams_sides_and_absent_source_cells_are_not_gaps(self):
        for covered in (slice(1, 3), slice(3, 4)):
            panels = self.plan.copy()
            panels[covered, :] = False
            self.assertIsNone(inspect(self.plan, [(panels, 6.)]))
        panels = self.plan.copy()
        panels[:, 8] = False
        self.assertIsNone(inspect(self.plan, [(panels, 6.)]))
        panels[:, 7:11] = False
        self.assertIsNone(inspect(panels, [(panels, 6.)]))

    def test_no_deck_profile_and_short_wide_patches(self):
        empty = inspect(self.plan, [])
        self.assertEqual("deck coverage", empty["kind"])
        self.assertEqual(80, empty["profile"]["cells"].count("x"))
        square = np.ones((9, 9), dtype=bool)
        partial = square.copy()
        partial[3:7] = False
        self.assertIsNone(inspect(square, [(partial, 6.)]))

    def test_diagonal_crossing_uses_distance_along_the_span(self):
        r, c = np.indices((34, 34))
        outline = abs(r-c) <= 3
        road = outline & (abs(r+c-32) > 5)
        lead = inspect(outline, [(road, 6.)])
        self.assertEqual("deck gap", lead["kind"])
        self.assertAlmostEqual(23., lead["x"], delta=2.)
        self.assertAlmostEqual(40., lead["z"], delta=2.)


if __name__ == "__main__":
    unittest.main()

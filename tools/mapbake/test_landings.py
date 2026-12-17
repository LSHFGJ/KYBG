"""A bridge can be intact up close and disappear into its low-detail bank."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from landings import approach_terrain, connect, stairs
from lucerne_spans import AXES


def plane(y):
    q = np.array([[0, y, 0], [0, y, 8], [8, y, 8], [8, y, 0]], dtype="<f4")
    return q[[[0, 1, 2], [0, 2, 3]]]


class LandingTest(unittest.TestCase):
    def test_only_the_neighbouring_bank_obscures_this_deck(self):
        deck = plane(5) + [252, 0, 0]
        stable = plane(4.95) + [248, 0, 0]
        other = plane(4.92) + [256, 0, 0]
        scene = SimpleNamespace(field=SimpleNamespace(origin=(0, 0)), detail=lambda key: b"source")
        overview = {"Low_0_0": stable, "Low_1_0": plane(5.4) + [256, 0, 0]}
        updates = {}
        report = {"kind": "city_span", "bounds_m": [252., 4., 0., 260., 5., 8.]}
        with patch("landings.read_mesh", return_value={"Ground": other}) as decode:
            connect(scene, "0_0", [report], detail={"Ground": stable}, decks=deck,
                    overview=overview, updates=updates)
        decode.assert_called_once_with(b"source")
        self.assertEqual({"Low_1_0"}, updates.keys())
        np.testing.assert_array_equal(other, updates["Low_1_0"])

    def test_uneven_banks_follow_detail_only_where_the_span_lands(self):
        deck = plane(5)
        ground = plane(4.96)
        for high in (4.1, 5.3):
            self.assertIs(ground, approach_terrain(ground, plane(high), deck))
        self.assertIsNone(approach_terrain(ground, plane(4.93), deck))
        self.assertIsNone(approach_terrain(plane(1), plane(.5), deck))
        self.assertIsNone(approach_terrain(ground, plane(5.3), deck+20))

    def test_only_the_stairs_that_meet_a_lucerne_deck_are_carried_over(self):
        axis = AXES["west"]
        anchor = axis.origin + axis.ends[1]*axis.direction
        step = plane(axis.floor[1])
        basis = np.array([axis.direction, axis.side])
        step[:, :, ::2] = anchor + (step[:, :, ::2]-[0, 4]) @ basis * .25
        ramp = step.copy()
        ramp[:, :, 1] -= np.maximum(0, (ramp[:, :, ::2]-anchor) @ axis.direction)
        actual = stairs(np.concatenate([ramp, step+12]))
        np.testing.assert_array_equal(actual, ramp)
        self.assertFalse(len(stairs(step+12)))

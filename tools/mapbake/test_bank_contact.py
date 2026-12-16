import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import bank_contact
from town_spans import L04


def panel(a, b, y, *, half=4.):
    p = [[a, y, -half], [a, y, half], [b, y, half], [b, y, -half]]
    return np.array(p, dtype=float)[[0, 1, 2, 2, 3, 0]].reshape(-1, 3, 3)


def approach():
    return dict(Ground=panel(-25., -10., 6.), deck_0=panel(-10., 12., 6.))


ROW = ["l4", .65, 0, 0, .65, 0., 0., 5.52]


class ContactTests(unittest.TestCase):
    def test_handles_mirrored_or_rotated_approaches(self):
        self.assertTrue(bank_contact.joined(ROW, approach()))
        rotated = [ROW[0], 0., -.65, -.65, 0., 310., 480., ROW[7]]
        layers = approach()
        for triangles in layers.values():
            x, z = triangles[:, :, 0].copy(), triangles[:, :, 2].copy()
            triangles[:, :, 0], triangles[:, :, 2] = 310. - z, 480. - x
        self.assertTrue(bank_contact.joined(rotated, layers))

    def test_no_deck_interior_gap_or_mismatched_elevation_stays_in_review(self):
        groups = [
            {"Ground": panel(-25., 15., 6.)},
            dict(approach(), Ground=panel(-25., -10., 5.2)),
            dict(approach(), Ground=panel(-25., -10., 6., half=1.)),
            dict(approach(), deck_0=panel(-10., 12., 6., half=1.)),
            dict(approach(), deck_0=panel(-9., 12., 6.)),
            dict(approach(), deck_0=panel(-10., 12., 12.)),
            dict(Ground=panel(-25., 10., 6.),
                 deck_0=np.concatenate([panel(-12., -8., 6.), panel(-6., 8., 6.)])),
        ]
        for i, layers in enumerate(groups):
            with self.subTest(i=i):
                self.assertFalse(bank_contact.joined(ROW, layers))

    def test_only_verified_end_pieces_gain_context(self):
        lead = dict(kind="deck gap", status="review", uid="a", tile="1_2",
                    reason="Gap.", model=L04, profile={"cells": "xx=="})
        other = dict(lead, model="Unknown")
        job = dict(instances=[("a", ROW)])
        snapshot = SimpleNamespace(slug="rondo", jobs={"1_2": job}, models={"l4": {"name": L04}})
        with patch.object(bank_contact, "_local_layers", return_value=lambda _: approach()):
            actual, unchanged = bank_contact.annotate(snapshot, "unused", [lead, other])
        self.assertEqual("context", actual["status"])
        self.assertEqual(lead["profile"], actual["profile"])
        self.assertEqual("review", lead["status"])
        self.assertEqual(other, unchanged)

    def test_sparse_tracks_and_voids_between_probes_are_not_a_road(self):
        strips = []
        for offset in (-2.4, 0., 2.4):
            strips.append(panel(-10., 12., 6., half=.1) + [0., 0., offset])
        approach_with_holes = dict(approach(), deck_0=np.concatenate(strips))
        self.assertFalse(bank_contact.joined(ROW, approach_with_holes))
        # A small gap in the ground must remain visible, even between stations.
        split = np.concatenate([panel(-25., -12.063, 6.), panel(-12.056, -10., 6.)])
        self.assertFalse(bank_contact.joined(ROW, dict(approach(), Ground=split)))

    def test_crossing_wall_and_excessive_grade_block_reclassification(self):
        wall = np.array([[[-7., 6., -3.], [-7., 9., -3.], [-7., 8., 3.]]])
        self.assertFalse(bank_contact.joined(ROW, dict(approach(), wall_1=wall)))
        self.assertTrue(bank_contact.joined(ROW, dict(approach(), wall_1=wall + [0., 4., 0.])))
        steep = panel(-10., -8.5, 6.)
        steep[:, :, 1] += steep[:, :, 0] + 10.
        ramp = np.concatenate([steep, panel(-8.5, 12., 7.5)])
        self.assertFalse(bank_contact.joined(ROW, dict(approach(), deck_0=ramp)))

    def test_missing_ground_does_not_trigger_invalid_arithmetic(self):
        island = panel(-10.8, -10., 6.)
        with np.errstate(invalid='raise'):
            self.assertFalse(bank_contact.joined(ROW, dict(approach(), Ground=island)))

    def test_only_a_surface_near_the_local_height_can_bridge_lateral_gaps(self):
        # A narrow slot between the centre and next sample, over a lower bank.
        ground = panel(-25., -10., 6.)
        ground[:, :, 1] += np.minimum(ground[:, :, 0]+10., 0.)*.14
        terrain = np.concatenate([ground, panel(-10., 12., 4.5)])
        deck = np.concatenate([panel(-10., 12., 6., half=2.) + [0., 0., -1.9],
                               panel(-10., 12., 6., half=2.) + [0., 0., 2.3]])
        self.assertFalse(bank_contact.joined(ROW, dict(Ground=terrain, deck_0=deck)))
        raised = panel(-10., 12., 6.2, half=.1) + [0., 0., .2]
        self.assertFalse(bank_contact.joined(ROW, dict(Ground=terrain, deck_0=np.vstack((deck, raised)))))
        self.assertTrue(bank_contact.joined(ROW, dict(approach(), Ground=terrain)))

    def test_deck_batch_can_itself_contain_a_blocking_wall(self):
        wall = np.array([[[-7., 6., -3.], [-7., 9., -3.], [-7., 8., 3.]]])
        layers = approach()
        layers['deck_0'] = np.concatenate((layers['deck_0'], wall))
        self.assertFalse(bank_contact.joined(ROW, layers))

    def test_sloped_vertical_fascia_is_compared_at_the_actual_overlap(self):
        layers = approach()
        for faces in layers.values():
            faces[:, :, 1] += faces[:, :, 2] * .2
        fascia = np.array([[[-10., 5.2, -4.], [-10., 6.8, 4.], [-10., 5., -4.]],
                           [[-10., 5., -4.], [-10., 6.8, 4.], [-10., 6.6, 4.]]])
        self.assertTrue(bank_contact.joined(ROW, dict(layers, wall_0=fascia)))
        raised = fascia + [0., .24, 0.]
        self.assertFalse(bank_contact.joined(ROW, dict(layers, wall_0=raised)))
        overhead = fascia + [0., 2.7, 0.]
        self.assertTrue(bank_contact.joined(ROW, dict(layers, roof_0=overhead)))

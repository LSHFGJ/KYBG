"""Whole-building coverage must not double count embedded and open parts."""
from types import SimpleNamespace
import unittest

import numpy as np

from survey import component_reason, samples


BUNKER = "SM_Summerland_Bunker_Small_01"
DOCK = "SM_Tiger_Shipyard_Tiger_Dock02"


def example(name):
    model = dict(name=name, bbox=[-4.8, -5.2, -9.11, 4.9, 4.8, .11])
    base = dict(name=BUNKER, bbox=[-5.58, -6.52, .06, 5.58, 5.58, 5.25])
    row = ["target", 0., -1., 1., 0., 455.96, 756.43, 17.01]
    other = ["shell", *row[1:]]
    raw = dict(instances=[("1/b/1", row), ("1/b/2", other)])
    snap = SimpleNamespace(slug="karakin", models={"target": model, "shell": base},
                           field=SimpleNamespace(sample=lambda x, z, raw: 22.3))
    return snap, raw, row


class RoofAudit(unittest.TestCase):
    def test_shared_bunker_cap_requires_geometry_pose_and_sampled_top(self):
        for name in (BUNKER + "_Shaft", BUNKER + "_SpiralStairs"):
            snap, raw, row = example(name)
            hit = np.full(5, 22.24)
            self.assertTrue(component_reason(snap, raw, row, hits=hit, mesh={}))
            # Measured low dome. Corners sit below the centre of the cap.
            dome = np.array([22.21, 21.87, 21.86, 21.94, 21.92])
            self.assertTrue(component_reason(snap, raw, row, hits=dome, mesh={}))
            self.assertIsNone(component_reason(snap, raw, row, hits=dome[::-1], mesh={}))
            self.assertIsNone(component_reason(snap, raw, row, hits=hit + .4, mesh={}))
            for v in (np.full(5, -np.inf), np.full(5, 23.52), np.array([*hit[:4], 35.])):
                self.assertIsNone(component_reason(snap, raw, row, hits=v, mesh={}))
            row[5] += 1
            self.assertIsNone(component_reason(snap, raw, row, hits=hit, mesh={}))
            row[5] -= 1
            snap.field.sample = lambda *args, **kwargs: 15.
            self.assertIsNone(component_reason(snap, raw, row, hits=hit, mesh={}))

    def test_tunnel_is_not_an_embedded_shaft(self):
        snap, raw, row = example("SM_Summerland_Tunnel_04")
        self.assertIsNone(component_reason(snap, raw, row, hits=np.full(5, 22.24), mesh={}))

    def test_only_open_wharves_with_matching_platforms_are_context(self):
        snap, raw, row = example(DOCK)
        snap.slug = "taego"
        target = snap.models["target"]
        xy = samples(target, row)
        x, z = xy[0]
        points = np.array([(x-5,17.12,z-5),(x+5,17.12,z-5),
                           (x+5,17.12,z+5),(x-5,17.12,z+5)])
        deck = points[[[0,1,2],[0,2,3]]]
        def check(surface, above=-np.inf):
            return component_reason(snap, raw, row, hits=np.full(5, above), mesh={"deck_0": surface})
        self.assertTrue(check(deck))
        self.assertIsNone(check(deck[:1]))
        self.assertIsNone(check(deck + [0, 2, 0]))
        self.assertIsNone(check(deck, 48.82))
        target["name"] += "_Warehouse"
        self.assertIsNone(check(deck))

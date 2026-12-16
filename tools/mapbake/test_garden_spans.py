"""Separate a supported channel crossing from its surveyed bank structures."""
import json
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline import packed_map
from tiled_pipeline.model_blocks import read_slice

import channel_spans
import garden_spans
from rules import special, replacement
from survey import heights
from test_channel_spans import ROOT, components


class LayoutTests(unittest.TestCase):
    def test_only_complete_bridges_and_known_neighbours(self):
        pieces = components()
        stone = dict(name="SM_Tiger_Temple_Floor_stone", transform=[1, 0, 0, 1, 1, 22])
        self.assertEqual(special("rondo", pieces+[stone]), "garden_span")
        self.assertFalse(garden_spans.matches("deston", pieces+[stone]))
        self.assertFalse(garden_spans.matches("rondo", pieces))
        self.assertFalse(garden_spans.matches("rondo", pieces[:-1]+[stone]))
        self.assertFalse(garden_spans.matches("rondo", pieces+[dict(stone, name="warehouse")]))
        self.assertFalse(garden_spans.matches("rondo", pieces+[dict(stone, name="SM_NE_Yugarden_Wall_01_Door")]))

    def test_road_above_wall_is_not_a_collision(self):
        profile = channel_spans._profile(components(), *channel_spans._layout(components()))
        road = np.array([[[-3., 2., -20.], [0., 2., 20.], [3., 2., -20.]]])
        block = np.array([[[0., -4., -1.], [0., 1., 3.], [0., 1., -1.]]])
        self.assertTrue(garden_spans.clear(profile, road, {"wall_0": block}))
        block[0, 1:, 1] = 4.
        self.assertFalse(garden_spans.clear(profile, road, {"wall_0": block}))


def audited_groups():
    ids = {"25_13": [62], "15_3": [128, 1911, 1909, 159], "14_3": [60],
           "22_6": [57], "9_15": [21], "10_22": [17]}
    data = json.loads((ROOT/"prepass.json").read_bytes())["data"]
    models = {}
    for span in data["models"]["blocks"].values():
        models.update(read_slice(ROOT/"models.pack", span))
    field = packed_map.open_field(ROOT, data["field"])
    for job in data["jobs"]:
        key = job["id"]
        if key not in ids:
            continue
        raw = packed_map.read_job(ROOT, job["span"])
        rows = dict(raw["instances"])
        for index in ids[key]:
            uid = f"{key}/b/{index}"
            members = next(f for f in raw["families"] if uid in f)
            parts = [instance_record(rows[u], models[rows[u][0]], key=u) for u in members]
            yield uid, parts, field


@unittest.skipUnless((ROOT/"prepass.json").exists(), "requires the local Rondo checkpoint")
class CrossingTests(unittest.TestCase):
    def test_open_route_and_surrounding_structures(self):
        count = 0
        for uid, parts, field in audited_groups():
            with self.subTest(uid=uid):
                self.assertEqual(special("rondo", parts), "garden_span")
                old = {"wall_0": np.ones((1, 3, 3))}
                mesh = replacement("garden_span", parts, old, field=field, fallback=None)
                self.assertIsNotNone(mesh)
                self.check_components(mesh, parts)
                self.check_surface(mesh, parts, field)
                count += 1
        self.assertEqual(9, count)

    def check_components(self, mesh, parts):
        others = [p for p in parts if p["name"] not in channel_spans.LIMITS]
        walls = np.concatenate([v for n, v in mesh.items() if n != "deck_0"]).reshape(-1, 3)
        for p in others:
            corner = np.concatenate(p["outlines"])
            lo, hi = p["vertical_bounds_m"]
            inside = ((walls[:, ::2] >= corner.min(0)-.08) & (walls[:, ::2] <= corner.max(0)+.08)).all(1)
            self.assertTrue((inside & (walls[:, 1] >= lo-.1) & (walls[:, 1] <= hi+.1)).any(), p["key"])
        for faces in mesh.values():
            a, b, c = faces.transpose(1, 0, 2)
            self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0))

    def check_surface(self, mesh, parts, field):
        pieces = [p for p in parts if p["name"] in channel_spans.LIMITS]
        profile = channel_spans._profile(pieces, *channel_spans._layout(pieces))
        deck = mesh["deck_0"]
        direction = profile.axis
        side = direction[::-1]*[1., -1.]
        along = (deck[:, :, ::2]-profile.origin) @ direction
        stations = np.linspace(along.min()+.06, along.max()-.06, 241)
        for offset in (-2., 0., 2.):
            pts = profile.origin + stations[:, None]*direction + side*offset
            top = heights(deck, pts)
            ground = np.array([field.sample(*p) for p in pts])
            self.assertTrue(np.isfinite(top).all())
            self.assertLess((ground-top).max(), .16)
            self.assertLess(abs(top-ground)[[0, -1]].max(), .2)
            self.assertLess(np.max(abs(np.diff(top)/np.diff(stations))), .35)

"""Rondo crossings with two approaches and a raised body envelope."""
import json
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline import packed_map
from tiled_pipeline.model_blocks import read_slice

from rules import special, replacement
from survey import heights
from town_spans import BOUNDS, DECK_DEPTH, L01, L04, OLD

ROOT = Path("target/atlas-input/rondo")


def part(name, frame, up):
    return dict(name=name, transform=frame, local_bounds_m=BOUNDS[name],
                origin_height_m=up, key=str(frame))


def components():
    return [part(L01, [1., 0., 0., 1., 0., 0.], 1.24),
            part(L01, [-1., 0., 0., -1., 0., 0.], 1.24),
            part(L04, [0., -.65, .65, 0., 0., 18.69], 1.52),
            part(L04, [0., .65, .65, 0., 0., -18.69], 1.52)]


class Banks:
    def sample(self, east, south, *, raw=False):
        ground = min(2.4, (abs(south)-27.) * .15 + 2.) + east*.02
        if not raw:
            return ground
        return 10. if abs(south) < 19 else max(ground, 2.)


def construct(parts, field):
    old = {"wall_0": np.ones((1, 3, 3))}
    return replacement("channel_span", parts, old, field=field, fallback=lambda _: None)


def actual_groups():
    data = json.loads((ROOT/"prepass.json").read_bytes())["data"]
    models = {}
    for span in data["models"]["blocks"].values():
        models.update(read_slice(ROOT/"models.pack", span))
    wanted = {"14_3": [62], "10_10": [15, 16], "7_9": [23, 24], "8_2": [27],
              "11_2": [20], "9_10": [5], "24_9": [1], "24_10": [0], "30_10": [493],
              "12_13": [49], "12_1": [14], "13_3": [2], "23_11": [47]}
    field = packed_map.open_field(ROOT, data["field"])
    for job in data["jobs"]:
        if job["id"] not in wanted:
            continue
        record = packed_map.read_job(ROOT, job["span"])
        rows = dict(record["instances"])
        for number in wanted[job["id"]]:
            key = f"{job['id']}/b/{number}"
            group = next(g for g in record["families"] if key in g)
            parts = [instance_record(rows[u], models[rows[u][0]], key=u) for u in group]
            yield key, parts, field


class ChannelTest(unittest.TestCase):
    def test_deck_has_no_internal_partitions_at_panel_joints(self):
        faces = construct(components(), Banks())["deck_0"]
        _, ids = np.unique(faces.reshape(-1, 3), axis=0, return_inverse=True)
        triangles = ids.reshape(-1, 3)
        directed = triangles[:, ((0, 1), (1, 2), (2, 0))].reshape(-1, 2)
        edges = np.sort(directed, axis=1)
        _, counts = np.unique(edges, axis=0, return_counts=True)
        self.assertEqual(set(counts), {2})
        self.assertEqual(len(np.unique(directed, axis=0)), len(directed))

    def test_old_bridge_pads_rest_on_the_bank_below_the_road(self):
        parts = [part(OLD, [0., 1., -1., 0., 0., 0.], .78),
                 part(L04, [0., -.65, .65, 0., 0., 12.35], 1.52),
                 part(L04, [0., .65, .65, 0., 0., -12.35], 1.52)]
        field = Banks()
        result = construct(parts, field)
        walls = result["wall_0"]
        self.assertLess(float(walls[:, :, 1].max()), 2.)
        for x in (-3.655, 3.655):
            for z in (-7.16, -3.355, 3.355, 7.16):
                pts = walls.reshape(-1, 3)
                pts = pts[(abs(pts[:, 0]-x) < .3) & (abs(pts[:, 2]-z) < .3)]
                self.assertGreaterEqual(len(pts), 8)
                self.assertLessEqual(pts[:, 1].min(), field.sample(x, z))
                self.assertGreaterEqual(pts[:, 1].max(), 2.-DECK_DEPTH)
        self.assertTrue((abs(walls[:, :, 0]) > 3.).all())

    def test_paired_approaches_require_opposite_ends_and_matching_seams(self):
        parts = components()
        self.assertEqual(special("rondo", parts), "channel_span")
        self.assertEqual(special("rondo", parts[::-1]), "channel_span")
        self.assertIsNone(special("deston", parts))
        self.assertIsNone(special("rondo", parts + [dict(parts[0], name="shed")]))
        self.assertIsNone(special("rondo", parts[:3]+parts[2:3]))
        parts[-1]["transform"][4] += .75
        self.assertIsNone(special("rondo", parts))

    def test_follows_the_lower_road_and_stops_at_the_bank(self):
        result = construct(components(), Banks())
        self.assertIsNotNone(result)
        faces = result["deck_0"]
        for offset in [-3., 0., 3.]:
            points = np.column_stack([np.full(201, offset), np.linspace(-22, 22, 201)])
            np.testing.assert_allclose(heights(faces, points), 2., atol=.08)
        self.assertTrue(24. < faces[:, :, 2].max() < 31.)
        self.assertTrue(-31. < faces[:, :, 2].min() < -24.)
        self.assertNotIn("roof_0", result)

    def test_moved_or_buried_approach_is_inconclusive(self):
        class Uneven(Banks):
            def sample(self, east, south, *, raw=False):
                if south > 12.:
                    return 4.
                return super().sample(east, south, raw=raw)

        self.assertIsNone(construct(components(), Uneven()))
        parts = components()
        parts[-1]["origin_height_m"] -= 1.5
        self.assertIsNone(construct(parts, Banks()))

    def test_rejects_collapsed_cross_sections(self):
        for index, component in ((0, 0), (2, 2)):
            parts = components()
            parts[index]["transform"][component] = 0.
            self.assertIsNone(special("rondo", parts))

    @unittest.skipUnless((ROOT/"prepass.json").is_file(), "requires Rondo checkpoint")
    def test_confirmed_axes_and_buried_exception(self):
        seen = set()
        for key, parts, field in actual_groups():
            with self.subTest(key=key):
                seen.add(key)
                result = construct(parts, field)
                if key.startswith("12_13/"):
                    self.assertIsNone(result)
                    continue
                self.assertEqual(special("rondo", parts), "channel_span")
                self.assertIsNotNone(result)
                self.check_surface(result["deck_0"], parts, field)
        self.assertEqual(len(seen), 15)

    def check_surface(self, faces, parts, field):
        endpoints = [p for p in parts if p["name"].endswith(("_L_04", "_L_03"))]
        a, b = (np.asarray(p["transform"][4:]) for p in endpoints)
        center = (a+b)/2
        direction = (a-b)/np.linalg.norm(a-b)
        side = np.array([direction[1], -direction[0]])
        stations = (faces[:, :, ::2] - center) @ direction
        self.assertLess(stations.min(), -np.linalg.norm(a-b)/2-3.)
        self.assertGreater(stations.max(), np.linalg.norm(a-b)/2+3.)
        top = np.mean([p["origin_height_m"]+.48 for p in endpoints])
        for offset in (-2., 0., 2.):
            along = np.linspace(stations.min()+.1, stations.max()-.1, 241)
            pts = center + along[:, None]*direction + offset*side
            values = heights(faces, pts)
            self.assertTrue(np.isfinite(values).all())
            self.assertLess(np.abs(np.diff(values)/np.diff(along)).max(), .35)
            self.assertLess(np.abs(values[np.abs(along) < 6.]-top).max(), .65)
            ground = np.array([field.sample(*p) for p in pts])
            self.assertLess((ground - values).max(), .16)
            self.assertLess(np.abs((values-ground)[[0, -1]]).max(), .2)
        a, b, c = faces.transpose(1, 0, 2)
        self.assertTrue((np.linalg.norm(np.cross(b-a, c-a), axis=1) > 1e-5).all())

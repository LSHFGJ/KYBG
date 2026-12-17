import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import zlib

import numpy as np

from compare import SITES, Site, write_comparison
from mesh_io import append_accessor, encode


def tile(path, nodes):
    doc = {"asset": {"version": "2.0"}, "nodes": [], "meshes": [],
           "accessors": [], "bufferViews": [], "scenes": [{"nodes": []}]}
    binary = bytearray()
    for name, values in nodes.items():
        attr = {"POSITION": append_accessor(doc, binary, values)}
        doc["scenes"][0]["nodes"].append(len(doc["nodes"]))
        doc["nodes"].append({"name": name, "mesh": len(doc["meshes"])})
        doc["meshes"].append({"primitives": [{"attributes": attr}]})
    path.write_bytes(encode(doc, binary))


def triangles(layer, name):
    raw = base64.b64decode(layer[name], validate=True)
    return np.frombuffer(raw, dtype="<f4").reshape(-1, 3, 3)


def inflate(block):
    return zlib.decompress(base64.b64decode(block["deflate"], validate=True))


class ComparisonTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.source, self.revised = root / "original", root / "revised"
        for directory in (self.source, self.revised):
            (directory / "tiles").mkdir(parents=True)
        self.page = root / "review.html"
        self.ground = np.array([[[3469, 0, 3147], [3472, 0, 3147], [3472, 0, 3148]]], "<f4")
        self.primary = "tiles/13_12.glb"
        self.other = "tiles/13_11.glb"

    def render_sites(self, **options):
        write_comparison(self.source, self.revised, self.page, **options)
        html = self.page.read_text(encoding="utf-8")
        self.assertNotIn("__SCENES__", html)
        self.assertNotIn("__STYLES__", html)
        self.assertIn("box-sizing:border-box", html.replace(" ", ""))
        self.assertIn("<title>KYBG · Map comparison</title>", html)
        scenes, _ = json.JSONDecoder().raw_decode(html.split("const scenes = ", 1)[1])
        return scenes

    def render(self):
        with patch("compare.SITES", SITES[:1]):
            scenes = self.render_sites()
        self.assertEqual(1, len(scenes))
        return scenes[0]

    def test_negative_origin_moves_both_tile_axes_but_not_world_geometry(self):
        site = Site("Haven", (285, 0, 285), width=20, yaw=0, pitch=30, reach=(8, 8))
        ground = np.array([[[285, 0, 285], [288, 0, 285], [288, 0, 286]]], "<f4")
        tile(self.source / "tiles/1_1.glb", {"Ground": ground})
        # With a zero origin the owner margin would incorrectly include both neighbors.
        for name in ("0_1", "1_0"):
            (self.source / f"tiles/{name}.glb").write_bytes(b"outside the search")
        scene, = self.render_sites(sites=[site], sea_level=None, origin=-55)
        self.assertEqual(list(site.center), scene["center"])
        self.assertNotIn("pan", scene)
        self.assertNotIn("zoom", scene)
        for view in ("before", "after"):
            self.assertNotIn("water", scene[view])
            np.testing.assert_array_equal(ground, triangles(scene[view], "ground"))

    def test_custom_sites_preserve_order_and_zero_water_level(self):
        tile(self.source / self.primary, {"Ground": self.ground})
        sites = [SITES[1], SITES[0]]
        scenes = self.render_sites(sites=sites, sea_level=0)
        self.assertEqual([site.title for site in sites], [scene["title"] for scene in scenes])
        for scene in scenes:
            for view in ("before", "after"):
                np.testing.assert_array_equal(0, triangles(scene[view], "water")[:, :, 1])

    def test_empty_site_list_does_not_load_default_locations(self):
        self.assertEqual([], self.render_sites(sites=[]))

    def test_cutaway_camera_is_scoped_to_the_selected_location(self):
        tile(self.source / self.primary, {"Ground": self.ground})
        first = Site("Attic", (3469, 0, 3147), 40, 0, 20, (30, 30), section=True)
        attic, yard = self.render_sites(sites=[first, SITES[0]])
        self.assertTrue(attic["section"])
        self.assertFalse(yard.get("section"))

    def test_default_overview_camera(self):
        tile(self.source / self.primary, {"Ground": self.ground})
        scene = self.render()
        self.assertEqual([-0.025, 0.045], scene["pan"])
        self.assertEqual(1.12, scene["zoom"])

    def test_large_unchanged_roles_share_one_lossless_block(self):
        values = np.repeat(self.ground, 128, axis=0)
        values[:, 0, 1] = np.arange(len(values)) * .125
        tile(self.source / self.primary, {"Ground": values, "roof_1": values})
        tile(self.revised / self.primary, {"Ground": values, "deck_0": values})
        scene = self.render()
        before, after = scene["before"], scene["after"]
        self.assertEqual(values.tobytes(), inflate(before["ground"]))
        self.assertLess(len(before["ground"]["deflate"]), values.nbytes)
        self.assertIsNone(after["ground"])
        self.assertNotIn("roof", after)
        self.assertEqual(values.tobytes(), inflate(after["deck"]))
        self.assertNotIn("same geometry", scene["note"])

    def test_shared_roles_are_local_to_each_crop(self):
        values = np.repeat(self.ground, 6, axis=0)
        values[3:, :, 0] += 45
        tile(self.source / self.primary, {"Ground": values})
        narrow = Site("Small", SITES[0].center, width=20, yaw=0, pitch=30, reach=(6, 6))
        scenes = self.render_sites(sites=[SITES[0], narrow], sea_level=None)
        for scene, expected in zip(scenes, [values, values[:3]], strict=True):
            self.assertIn("same geometry", scene["note"])
            self.assertEqual(expected.tobytes(), inflate(scene["before"]["ground"]))
            self.assertIsNone(scene["after"]["ground"])

    def test_signed_zero_changes_are_not_aliased(self):
        values = np.repeat(self.ground, 3, axis=0)
        revised = values.copy()
        revised[1, 0, 1] = -0.0
        tile(self.source / self.primary, {"Ground": values})
        tile(self.revised / self.primary, {"Ground": revised})
        scene = self.render()
        self.assertNotIn("same geometry", scene["note"])
        self.assertEqual(values.tobytes(), inflate(scene["before"]["ground"]))
        self.assertEqual(revised.tobytes(), inflate(scene["after"]["ground"]))

    def test_replacement_removes_old_nodes_and_keeps_neighbor(self):
        roof = self.ground + [0, 8, 0]
        tile(self.source / self.primary, {"Ground": self.ground, "roof_1": roof})
        deck = self.ground + [0, 1, 0]
        tile(self.revised / self.primary, {"Ground": self.ground, "deck_0": deck})
        wall = self.ground - [0, 0, 90]
        tile(self.source / self.other, {"wall_-1": wall, "wall_1": wall + [0, 4, 0]})
        scene = self.render()
        before, after = scene["before"], scene["after"]
        self.assertNotIn("same geometry", scene["note"])
        self.assertNotIn("deck", before)
        self.assertNotIn("roof", after)
        np.testing.assert_array_equal(roof, triangles(before, "roof"))
        np.testing.assert_array_equal(deck, triangles(after, "deck"))
        self.assertEqual(before["wall"], after["wall"])
        self.assertEqual(2, len(triangles(after, "wall")))
        np.testing.assert_array_equal(self.ground, triangles(after, "ground"))
        np.testing.assert_allclose(-2.2, triangles(after, "water")[:, :, 1])

    def test_preserves_crossing_triangles_and_skips_distant_geometry(self):
        crossing = np.array([[[3000, 5, 3147], [4000, 5, 3147], [3000, 5, 3149]]])
        distant = self.ground + [2000, 0, 0]
        tile(self.source / self.primary, {"Ground": self.ground, "deck_0": np.vstack((crossing, distant))})
        (self.source / "tiles/0_0.glb").write_bytes(b"unrelated")
        scene = self.render()
        self.assertEqual(scene["before"], scene["after"])
        self.assertIn("same geometry", scene["note"])
        np.testing.assert_array_equal(crossing, triangles(scene["before"], "deck"))

    def test_incomplete_replacement_does_not_fall_back(self):
        tile(self.source / self.primary, {"Ground": self.ground})
        (self.revised / self.primary).write_bytes(b"invalid")
        with self.assertRaises(ValueError):
            self.render()
        self.assertFalse(self.page.exists())

    def test_empty_source_cannot_produce_a_water_only_comparison(self):
        with self.assertRaisesRegex(ValueError, "No original geometry"):
            self.render()
        self.assertFalse(self.page.exists())

    def test_site_order_and_framing(self):
        self.assertEqual([(3469, 3147), (3472, 3108), (3513, 3221), (3408, 3233),
                          (5518, 5560), (3535, 5694), (1578, 2485), (3457, 2970)],
                         [site.center[::2] for site in SITES[:8]])
        self.assertTrue(-90 < SITES[0].yaw < 0)
        self.assertGreater(SITES[0].pitch, 31)
        self.assertGreater(SITES[4].width, 466)
        self.assertGreater(SITES[5].width, 550)


if __name__ == "__main__":
    unittest.main()

import base64
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import numpy as np

from compare import SITES, write_comparison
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

    def render(self):
        with patch("compare.SITES", SITES[:1]):
            write_comparison(self.source, self.revised, self.page)
        html = self.page.read_text(encoding="utf-8")
        self.assertNotIn("__SCENES__", html)
        scenes, _ = json.JSONDecoder().raw_decode(html.split("const scenes = ", 1)[1])
        self.assertEqual(1, len(scenes))
        return scenes[0]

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

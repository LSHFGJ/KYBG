import unittest
import numpy as np
from engine.glb import Scene
from mesh_io import read_mesh, replace_mesh, encode
import glb_mesh


class MeshTests(unittest.TestCase):
    def setUp(self):
        scene = Scene(extras={"units": "metres"})
        self.tri = np.array([[[0, 0, 0], [1, 0, 0], [0, 0, 1]]], dtype=np.float32)
        scene.mesh("Ground", {"POSITION": self.tri.reshape(-1, 3),
                               "NORMAL": np.ones((3, 3), np.float32),
                               "indices": np.array([0, 1, 2])}, material=0,
                   extras={"role": "ground"})
        self.blob = encode(scene.doc, scene.binary)

    def test_roundtrip_and_changes(self):
        np.testing.assert_array_equal(self.tri, read_mesh(self.blob)["Ground"])
        new = replace_mesh(self.blob, {"deck_0": self.tri + 2})
        np.testing.assert_array_equal(self.tri, read_mesh(new)["Ground"])
        np.testing.assert_array_equal(self.tri + 2, read_mesh(new)["deck_0"])
        self.assertNotIn("Ground", read_mesh(replace_mesh(new, {"Ground": self.tri[:0]})))

    def test_indexed_replacement_and_node_removal(self):
        square = np.concatenate([self.tri, self.tri.copy()])
        blob = replace_mesh(self.blob, {"roof_0": square, "deck_0": self.tri})
        blob = replace_mesh(blob, {"Ground": self.tri[:0], "deck_0": self.tri + 4})
        doc, data = glb_mesh.read_glb(blob)
        self.assertEqual(["roof_0", "deck_0"], [n["name"] for n in doc["nodes"]])
        self.assertEqual([0, 1], doc["scenes"][0]["nodes"])
        for node in doc["nodes"]:
            primitive = doc["meshes"][node["mesh"]]["primitives"][0]
            indices = glb_mesh.accessor((doc, data), primitive["indices"]).ravel()
            positions = glb_mesh.accessor((doc, data), primitive["attributes"]["POSITION"])
            self.assertEqual(5123, doc["accessors"][primitive["indices"]]["componentType"])
            self.assertEqual(3, len(positions))
            self.assertLess(int(indices.max()), len(positions))
        np.testing.assert_array_equal(square, read_mesh(blob)["roof_0"])

    def test_large_index_type(self):
        values = np.arange(65538 * 3, dtype=np.float32).reshape(-1, 3, 3)
        blob = replace_mesh(self.blob, {"roof_0": values})
        doc, _ = glb_mesh.read_glb(blob)
        primitive = doc["meshes"][doc["nodes"][-1]["mesh"]]["primitives"][0]
        self.assertEqual(5125, doc["accessors"][primitive["indices"]]["componentType"])

    def test_changed_terrain_uses_one_normal_per_grid_point_and_keeps_hard_edges_elsewhere(self):
        slope = np.array([[[1, 0, 0], [1, 1, 1], [0, 0, 1]]], dtype=np.float32)
        ramp = np.concatenate([self.tri, slope])
        values = {"Low_1_2": ramp, "wall_0": ramp, "City_1_2": ramp}
        blob = replace_mesh(self.blob, values)
        decoded = read_mesh(blob)
        doc, data = glb_mesh.read_glb(blob)
        for node in doc["nodes"][1:]:
            name = node["name"]
            np.testing.assert_array_equal(ramp, decoded[name])
            primitive = doc["meshes"][node["mesh"]]["primitives"][0]
            attrs = primitive["attributes"]
            normal = glb_mesh.accessor((doc, data), attrs["NORMAL"])
            expected = 4 if name == "Low_1_2" else 6
            self.assertEqual(expected, doc["accessors"][attrs["POSITION"]]["count"])
            self.assertEqual(expected, len(normal))
            np.testing.assert_allclose(np.linalg.norm(normal, axis=1), 1., atol=1.e-6)

    def test_untouched_normals_and_material(self):
        blob = replace_mesh(self.blob, {"Low_5_6": self.tri})
        before, old_data = glb_mesh.read_glb(self.blob)
        after, new_data = glb_mesh.read_glb(blob)
        old_prim = before["meshes"][0]["primitives"][0]
        ground = after["nodes"][0]
        new_prim = after["meshes"][ground["mesh"]]["primitives"][0]
        np.testing.assert_array_equal(
            glb_mesh.accessor((before, old_data), old_prim["attributes"]["NORMAL"]),
            glb_mesh.accessor((after, new_data), new_prim["attributes"]["NORMAL"]))
        added = after["meshes"][after["nodes"][-1]["mesh"]]["primitives"][0]
        self.assertEqual(old_prim["material"], added["material"])

    def test_origin_rejected(self):
        scene = Scene(extras={"render_origin_m": [1, 0]})
        with self.assertRaises(ValueError):
            read_mesh(encode(scene.doc, scene.binary))


if __name__ == "__main__":
    unittest.main()

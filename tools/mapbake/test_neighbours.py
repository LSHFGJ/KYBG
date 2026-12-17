"""Only the owning cell may write faces, even across tile boundaries."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

import numpy as np

from mesh_io import append_accessor, encode, read_mesh
from garage_frames import BOUNDS
from panels import _panels, complete
from station_canopies import NAME, SOURCE_BOUNDS


def blob(layer, x):
    doc = dict(asset={"version": "2.0"}, nodes=[{"name": layer, "mesh": 0}],
               accessors=[], bufferViews=[], scenes=[{"nodes": [0]}])
    tri = np.array([[x, 12.31, 0], [x+4, 12.31, 0], [x, 12.31, 8]], dtype="<f4")
    binary = bytearray()
    attr = {"POSITION": append_accessor(doc, binary, tri)}
    doc["meshes"] = [{"primitives": [{"attributes": attr}]}]
    return encode(doc, binary)


def snapshot():
    models = {"a": dict(name=NAME, bbox=SOURCE_BOUNDS)}
    job = dict(instances=[("id", ["a", 1, 0, 0, 1, 255, 5, 3, 0])])
    tiles = {"0_0": blob("Ground", 10), "1_0": blob("roof_1", 254)}
    # Both posts land on flat terrain at the placement elevation.
    field = SimpleNamespace(sample=lambda x, z: 3.)
    return SimpleNamespace(slug="deston", models=models, field=field, tiles=tiles,
                           jobs={"0_0": job, "1_0": {}}, detail=tiles.__getitem__,
                           overview=blob("City_0_0", 5))


class NeighbourTests(unittest.TestCase):
    def test_adjacent_owner_counts_as_roof_coverage(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / "tiles").mkdir()
            changes = {}
            complete(snapshot(), root, changes)
            self.assertFalse(changes)
            self.assertFalse(list((root / "tiles").iterdir()))

    def test_revised_geometry_wins_and_is_not_copied_to_other_owner(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / "tiles").mkdir()
            near = root / "tiles/1_0.glb"
            near.write_bytes(blob("wall_1", 265))
            changes = {}
            complete(snapshot(), root, changes)
            self.assertEqual(["0_0"], list(changes))
            mesh = read_mesh((root / "tiles/0_0.glb").read_bytes())
            self.assertEqual({"Ground", "wall_0", "roof_0"}, set(mesh))
            self.assertEqual({"wall_1"}, set(read_mesh(near.read_bytes())))

    def test_two_unassigned_parts_at_a_shared_pivot_produce_one_candidate(self):
        names = ["SM_NE_GarageCFrame_01", "SM_NE_GarageCFrame_04"]
        s = SimpleNamespace(slug="rondo", models={k: dict(name=k, bbox=BOUNDS[k])
                                                 for k in names})
        rows = [(k, [k, 1, 0, 0, 1, 70., 35., 1, 0]) for k in names]
        candidates = list(_panels(s, dict(instances=rows)))
        self.assertEqual(1, len(candidates))
        self.assertEqual(names, [p["name"] for p in candidates[0].parts])

"""Check the shared edges and terrain beneath the three shoreline panels."""
import json
from pathlib import Path
import unittest

import numpy as np
from shapely import contains_xy
from shapely.geometry import Polygon

import boardwalk_grade
from forms import prism
from landings import _local_heights
from mesh_io import read_mesh
from survey import heights
from west_boardwalk import RING

ROOT = Path("target/atlas-input/vikendi")
SOURCE = Path("target/atlas-glb/vikendi")
WEST = ("3_19", 4)
EAST = ("27_19", 22)
END = ("27_20", 1)


def sample(plan):
    x, z, east, south = plan.bounds
    points = np.mgrid[x:east:.15, z:south:.15].reshape(2, -1).T
    return points[contains_xy(plan.buffer(-.01), *points.T)]


def tile(key):
    return (SOURCE / "tiles" / (key + ".glb")).read_bytes()


@unittest.skipUnless((ROOT/"prepass.json").exists() and (SOURCE/"overview_terrain.glb").exists(),
                     "requires the local Vikendi checkpoint and original tiles")
class GradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tiled_pipeline import packed_map
        jobs = json.loads((ROOT / "prepass.json").read_bytes())["data"]["jobs"]
        plans = {WEST: Polygon(RING[:9])}
        for key, i in (EAST, END):
            span = next(j["span"] for j in jobs if j["id"] == key)
            plans[key, i] = Polygon(packed_map.read_job(ROOT, span)["decks"][i])
        cls.plans = plans
        cls.low = read_mesh((SOURCE / "overview_terrain.glb").read_bytes())

    def setUp(self):
        self.panels = {}
        for (key, i), plan in self.plans.items():
            top = .2 if key == WEST[0] else 29.6
            self.panels[key] = {i: prism(plan, bottom=top-.38, top=top)}
        self.updates = {}
        boardwalk_grade.connect(self.panels, tile, overview=self.low, updates=self.updates)

    def ground(self, key, points, *, far):
        cells = [WEST[0]] if key == WEST[0] else [EAST[0], END[0]]
        meshes = []
        for name in cells:
            if far:
                meshes.append(self.updates.get("Low_" + name, self.low["Low_" + name]))
            else:
                meshes.append(read_mesh(tile(name))["Ground"])
        return np.maximum.reduce([_local_heights(m, points) for m in meshes])

    def test_contact_without_occlusion_in_either_lod(self):
        for (key, i), plan in self.plans.items():
            with self.subTest(tile=key):
                points = sample(plan)
                surface = heights(self.panels[key][i], points)
                for far in (True, False):
                    ground = self.ground(key, points, far=far)
                    self.assertGreater(float((surface-ground).min()), .005)
                    self.assertLess(float((surface-ground).min()), .38)

    def test_hinges_are_level_and_shared_ends_move_together(self):
        for (key, i), indexes, level in ((WEST, (6, 7), .2), (EAST, (1, 2), 29.6)):
            hinge = np.array(self.plans[key, i].exterior.coords, dtype="f4")[list(indexes)]
            np.testing.assert_allclose(heights(self.panels[key][i], hinge), level, atol=.001)
        edge = np.array(self.plans[EAST].exterior.coords, dtype="f4")[[4, 5]]
        first = heights(self.panels[EAST[0]][EAST[1]], edge)
        second = heights(self.panels[END[0]][END[1]], edge)
        self.assertGreater(first.max(), 30.)
        np.testing.assert_allclose(first, second, atol=.001)

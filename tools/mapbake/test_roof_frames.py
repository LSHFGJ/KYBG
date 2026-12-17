import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import batch
from forms import Mesh
from house_groups import Plan
from roof_frames import BEAM, MODULE, FrameIndex, layout
from survey import heights


def hut():
    # The two roof slopes are the only recovered parts of this cabin.
    mesh = Mesh(dict(transform=[1, 0, 0, 1, 50., 50.], origin_height_m=0))
    for edge in (-3., 3.):
        mesh.panel([(0, 6.9, -5), (edge, 3.9, -5), (edge, 3.9, 5), (0, 6.9, 5)], .1)
    return {"roof_0": mesh.faces("roof_0")}


class FlatSurvey(FrameIndex):
    def __init__(self, entries=()):
        rows = dict(instances=entries)
        super().__init__(SimpleNamespace(models={"u": {"name": BEAM}}, jobs={"outside": rows}))

    def ground(self, points):
        return np.zeros(len(points)), np.zeros(len(points), dtype=bool)


class DispatchTests(unittest.TestCase):
    def test_partial_batch_includes_roof_frames_for_every_dispatched_owner(self):
        snapshot = SimpleNamespace(slug="sanhok", models={}, jobs={})
        approved = Plan()
        plans = {"4_12": approved}
        args = ((snapshot, plans, {}, {}, {}), {}, None)
        with patch.object(batch, "ProcessPoolExecutor") as executor:
            executor.return_value.__enter__.return_value.map.return_value = []
            batch._rebuild_tiles(["4_12", "7_6"], args, 1)
        self.assertIs(approved, plans["4_12"])
        self.assertIsInstance(approved.frames, FrameIndex)
        self.assertIs(approved.frames, plans["7_6"].frames)


class SupportTests(unittest.TestCase):
    def setUp(self):
        self.parts = [dict(name=MODULE, transform=(1., 0., 0., 1., 50., 50.))]
        self.layers = hut()

    def test_unbacked_roof_has_grounded_perimeter_and_a_clear_center(self):
        built = FlatSurvey().attach("thatch", self.parts, self.layers)
        self.assertIs(built["roof_0"], self.layers["roof_0"])
        frame = built["wall_0"]
        self.assertLess(float(frame[:, :, 1].min()), 0)
        self.assertTrue(np.all(np.abs(frame[:, :, 0] - 50) > 1.5))
        for x in (-1, 1):
            for z in (-1, 1):
                col = frame[((frame[:, :, 0]-50)*x > 0).all(axis=1) &
                            ((frame[:, :, 2]-50)*z > 0).all(axis=1)]
                self.assertGreater(len(col), 0)
                ground = col[:, :, 1].min()
                self.assertLess(ground, 0)
                point = (col[:, :, ::2].min((0, 1)) + col[:, :, ::2].max((0, 1))) / 2
                top = heights(built["roof_0"], point[None, :])[0]
                self.assertAlmostEqual(top, float(col[:, :, 1].max()), delta=.13)

    def test_outside_owner_is_considered_but_collapsed_placements_are_not_posts(self):
        site = FlatSurvey([("unused", ["u", 1, 0, 0, 0, 52., 48., .8]),
                           ("post", ["u", 1, 0, 0, 1, 52., 52., .8])])
        np.testing.assert_allclose(site.anchors[BEAM], [[52., 52., .8]])

    def test_no_post_or_header_pokes_through_the_slope(self):
        built = FlatSurvey().attach("thatch", self.parts, self.layers)
        corners = built["wall_0"].reshape(-1, 3)
        actual = heights(built["roof_0"], corners[:, ::2])
        self.assertTrue(np.all(corners[:, 1] < actual))

    def test_existing_layers_survive_and_unknown_kind_is_untouched(self):
        walls = np.full((2, 3, 3), 71., dtype="<f4")
        self.layers["wall_0"] = walls
        site = FlatSurvey()
        revised = site.attach("thatch", self.parts, self.layers)
        np.testing.assert_array_equal(walls, revised["wall_0"][:2])
        self.assertIs(site.attach("town_roof", self.parts, self.layers), self.layers)
        frame = layout(self.parts, self.layers["roof_0"], "thatch")
        np.testing.assert_allclose(frame.center, [50, 50])
        np.testing.assert_allclose(frame.half, [3, 5])

    def test_stair_at_one_corner_must_stay_open(self):
        site = FlatSurvey()
        site.ground = lambda p: (np.zeros(len(p)), ((p[:, 0] < 50) & (p[:, 1] < 50)))
        frame = site.attach("thatch", self.parts, self.layers)["wall_0"]
        blocked = (frame[:, :, 0] < 50) & (frame[:, :, 2] < 50) & (frame[:, :, 1] < 2)
        self.assertFalse(blocked.any())

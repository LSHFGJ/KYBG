"""Integration boundaries between source jobs, rule selection and published geometry."""
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import panels
import residential_rows
import rules
import station_canopies
from test_jungle_houses import fixture, floor
from snapshot import families, review


def awning(slug="deston"):
    job = dict(instances=[("a", ["A", 1, 0, 0, 1, 115, 120, 3, 0])])
    model = dict(name=station_canopies.NAME, bbox=station_canopies.SOURCE_BOUNDS.tolist())
    return SimpleNamespace(slug=slug, models={"A": model}), job


class IndependentPlacementTests(unittest.TestCase):
    def test_pier_cap_is_not_a_whole_board(self):
        model = dict(name="SM_Baltic_HS_Dock_A", bbox=[-4.5, -1.25, -.28, 4.5, 1.25, 0])
        job = dict(instances=[("board", ["A", 1, 0, 0, 1, 22, 7, 2, 0])])
        candidates = list(panels._panels(SimpleNamespace(slug="erangel", models={"A": model}), job))
        cap = np.array([[[21.5, 1.95, 6.5], [21.5, 1.95, 7.5], [22.5, 1.95, 7]]], dtype="<f4")
        with patch("panels.read_mesh", return_value={"wall_0": cap}):
            layers, notes, _ = panels._restore(candidates, b"", field=None)
        self.assertEqual(["board"], [note["kind"] for note in notes])
        self.assertEqual(2, layers["deck_0"][:, :, 1].max())
        # Neither an existing board nor an overlapping slab may be doubled.
        with patch("panels.read_mesh", return_value={"slab_0": layers["deck_0"]}):
            self.assertEqual(({}, [], []), panels._restore(candidates, b"", field=None))

    def test_overlapping_dock_ends_share_the_existing_surface(self):
        model = dict(name="SM_Baltic_HS_Dock_A", bbox=[-4.5, -1.25, -.28, 4.5, 1.25, 0])
        job = dict(instances=[("a", ["A", 1, 0, 0, 1, 22, 7, 2, 0]),
                              ("b", ["A", 1, 0, 0, 1, 30.5, 7, 2, 0])])
        candidates = list(panels._panels(SimpleNamespace(slug="erangel", models={"A": model}), job))
        with patch("panels.read_mesh", return_value={}):
            layers, notes, _ = panels._restore(candidates, b"", field=None)
        self.assertEqual(2, len(notes))
        area = sum(n["after"]["deck_area_m2"] for n in notes)
        self.assertAlmostEqual(17.5 * 2.5, area, delta=.1)
        self.assertEqual(35, layers["deck_0"][:, :, 0].max())

    def test_map_and_family_are_both_checked(self):
        snapshot, job = awning()
        grouped = dict(job, families=[["a"]])
        self.assertEqual([], list(panels._panels(snapshot, grouped)))
        self.assertEqual([], list(panels._panels(*awning("vikendi"))))
        self.assertEqual(1, len(list(panels._panels(snapshot, job))))

    def test_existing_and_just_added_layers_prevent_duplicate_awnings(self):
        candidates = list(panels._panels(*awning()))
        ground = SimpleNamespace(sample=lambda x, z: 3.)
        self.assertTrue(candidates)
        base = np.array([[[0, 1, 0], [10, 1, 0], [0, 1, 10]]], dtype="<f4")
        with patch("panels.read_mesh", return_value={"wall_0": base}):
            layers, notes, far = panels._restore(candidates * 2, b"", field=ground)
        self.assertEqual(["canopy"], [n["kind"] for n in notes])
        self.assertEqual({"wall_0", "roof_0"}, set(layers))
        np.testing.assert_array_equal(layers["wall_0"][:1], base)
        self.assertEqual(len(layers["roof_0"]) + len(layers["wall_0"]) - 1, sum(map(len, far)))
        with patch("panels.read_mesh", return_value=layers):
            self.assertEqual(({}, [], []), panels._restore(candidates, b"", field=ground))

    def test_source_screening_recognizes_only_the_intended_map(self):
        models = {"M": {"name": "SM_Tiger_Crane_02"}}
        job = dict(instances=[("p", ["M", -.342, -.9397, .9397, -.342, 6155.12, 1430.98, 2.69])],
                   families=[["p"]])
        parts, _ = next(families(job, models, "taego"))
        self.assertEqual("tiger_crane", review(parts, has_deck=True, slug="taego")["proposal"])
        self.assertIsNone(review(parts, has_deck=True, slug="rondo")["proposal"])

    def test_group_context_reaches_the_builder_intact(self):
        group = dict(doors=[{"key": "preserve-this-opening"}])
        with patch.object(residential_rows, "build", return_value=None) as build:
            result = rules.replacement("row_roof", [], {}, group=group, field=None,
                                       fallback=self.fail)
        self.assertIsNone(result)
        build.assert_called_once_with([], {}, None, group=group)

    def test_floor_is_not_hidden_as_a_roof_in_the_reassembled_house(self):
        from house_groups import replace, schedule
        source = fixture()
        house = schedule(source)["0_0"].houses["anchor"]
        stairs = floor() - [1, 1, 1]
        layers = replace(house, {"roof_0": floor(), "stair_0": stairs})
        np.testing.assert_array_equal(layers["slab_0"], floor())
        np.testing.assert_array_equal(layers["stair_0"], stairs)
        self.assertGreater(layers["roof_0"][:, :, 1].min(), 15)

    def test_trailer_canopy_is_not_an_ordinary_trailer(self):
        name = "Heaven_Trailer_01"
        self.assertEqual("cargo", panels.RESTORERS["deston", name][0])
        self.assertNotIn(("rondo", name), panels.RESTORERS)
        self.assertEqual("trailer", panels.RESTORERS["deston", "Kiki_Trailer"][0])
        self.assertIsNone(rules.special("erangel", [dict(name=name)]))
        self.assertIn("minor_span", rules.COMPLEXES)

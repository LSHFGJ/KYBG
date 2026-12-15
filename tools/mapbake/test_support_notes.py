"""A missing panel is not enough evidence to put a roof in midair."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch
import unittest

from panels import ASSEMBLIES
from support_notes import inspect_supports
from test_large_eaves import Field, part, support
from test_neighbours import blob
from test_medium_wings import fixture


class SupportTests(unittest.TestCase):
    def test_only_surveyed_map_uses_both_templates(self):
        for slug, templates in ASSEMBLIES.items():
            matches = {k for k, _ in templates} & {"medium_panels", "town_sheet"}
            self.assertEqual({"medium_panels", "town_sheet"} if slug == "sanhok" else set(),
                             matches)
        self.assertEqual([], inspect_supports(SimpleNamespace(slug="erangel"), None))

    def test_record_missing_posts_but_include_layers_across_the_boundary(self):
        snap = SimpleNamespace(slug="sanhok", field=Field(), jobs={"7_10": {}}, models={},
                               tiles={"7_10": {}}, detail=lambda key: blob("Ground", 10))
        anchor = dict(part(), key="7_10/b/1")
        near = dict(part(1884.50, 2798.49, 8.86), key="7_10/b/2")
        group = [("7_10", [anchor, near])]
        with TemporaryDirectory() as root, patch("large_eaves.collect", return_value=group):
            result, = inspect_supports(snap, Path(root))
            self.assertEqual("context", result["status"])
            self.assertEqual("7_10/b/1", result["uid"])
            self.assertIn("missing", result["reason"])
            self.assertGreater(result["area_m2"], 2.)
            with patch("neighbours.Neighbours.around", return_value={"wall_0": support()}):
                self.assertFalse(inspect_supports(snap, Path(root)))

    def test_unverified_slope_remains_context(self):
        snap = SimpleNamespace(slug="sanhok", field=Field(), jobs={}, models={},
                               tiles={"0_0": {}}, detail=lambda key: blob("Ground", 10))
        group = [("0_0", fixture())]
        with TemporaryDirectory() as root, patch("medium_wings.collect", return_value=group):
            result, = inspect_supports(snap, Path(root))
        self.assertEqual(("context", "roof support"), (result["status"], result["kind"]))
        self.assertTrue(result["reason"])

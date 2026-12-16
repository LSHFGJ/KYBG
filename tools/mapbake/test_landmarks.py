"""Resolve local review coordinates against the matching map's place labels."""
import json
from pathlib import Path
import tempfile
import unittest

from landmarks import annotate, read_places
from review import render_index


class LandmarkTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.path = self.root / "places.json"
        self.extent = [0, 0, 8160, 8160]
        self.boatyard = {"name": "Boatyard", "x": 3494.9, "y": 3154.9, "rank": 3}

    def places(self, entries):
        self.path.write_text(json.dumps(entries), encoding="utf-8")
        return read_places(self.path, self.extent)

    def test_world_coordinates_and_distance_do_not_change_evidence_or_order(self):
        other = {"name": "Other", "x": 3154.9, "y": 3494.9, "rank": 1}
        labels = self.places([other, self.boatyard])
        lead = dict(x=3393.73, z=3221.7, comparison="map/13_12_0/compare.html#0", status="review")
        revised = dict(x=3154.9, z=3494.9, status="revised")
        evidence = [lead.copy(), revised.copy()]
        annotate(evidence, labels)
        self.assertEqual([dict(lead, landmark="Boatyard", landmark_m=121),
                          dict(revised, landmark="Other", landmark_m=0)], evidence)

    def test_absent_or_invalid_place_data(self):
        row = dict(x=200., z=300.)
        annotate([row], [])
        self.assertEqual(dict(x=200., z=300.), row)
        for field, value in [("x", -2), ("name", "  "), ("y", float("nan")), ("x", None)]:
            with self.subTest(field=field), self.assertRaises(ValueError):
                self.places([dict(self.boatyard, **{field: value})])

    def test_titles_are_data_in_the_offline_report(self):
        label = "</script><img>"
        rows = [dict(x=200., z=300.)]
        annotate(rows, self.places([dict(self.boatyard, name=label)]))
        render_index(self.root, [{"findings": rows}])
        page = (self.root / "coverage.html").read_text(encoding="utf-8")
        self.assertNotIn(label, page)
        self.assertIn(r"\u003c/script>\u003cimg>", page)

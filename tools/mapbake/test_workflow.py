from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from atlas import checkpoint
from publish import verify_sources
from review import _rows, render_index, roof_findings


class WorkflowTests(unittest.TestCase):
    def test_keep_equipment_probes_out_of_building_queue(self):
        leads = [dict(tile="1_1", uid=str(i), model=name, kind="roof sample",
                      reason="No roof hit.", status="review") for i, name in enumerate(
            ("SM_Tiger_Shipyard_GantrycraneBig_01_Side", "SM_Baltic_Wharf_Ramp_01",
             "City_Warehouse_04_Indoor", "CraneHouse_Store"))]
        snap = SimpleNamespace(jobs={"1_1": {}}, models={})
        rows = list(roof_findings(snap, leads))
        self.assertEqual(["context", "context", "review", "review"], [r["status"] for r in rows])
        self.assertTrue(all(r["status"] == "review" for r in leads))

    def test_lower_storey_requires_a_matching_placed_upper_floor(self):
        models = {k: dict(name=f"Town_0{n}_{floor}F_INT", bbox=[0, 0, 0, 10, 10, peak])
                  for k, n, floor, peak in [("a", 1, 1, 3), ("b", 1, 2, 7), ("c", 2, 2, 8)]}
        lead = dict(tile="1_1", uid="A", model=models["a"]["name"], kind="roof sample",
                    reason="Roof samples above source peak by a median 4.2 m.", status="review")
        for upper, x, expected in [("b", .01, "context"), ("b", 12, "review"), ("c", 0, "review")]:
            job = dict(instances=[("A", ["a", 1, 0, 0, 1, 0, 0, 4]),
                                  ("B", [upper, 1, 0, 0, 1, x, 0, 4])], families=[["A", "B"]])
            snap = SimpleNamespace(jobs={"1_1": job}, models=models)
            row, = roof_findings(snap, [lead])
            self.assertEqual(expected, row["status"])
            lead2 = dict(lead, reason="No roof hit.")
            self.assertEqual("review", next(roof_findings(snap, [lead2]))["status"])

    def test_never_mix_checkpoint_versions(self):
        with TemporaryDirectory() as root:
            base = Path(root)
            one = base / "haven-a" / "native"
            one.mkdir(parents=True)
            (one / "prepass.json").touch()
            self.assertEqual(one, checkpoint(base, "haven"))
            two = base / "haven-b" / "native"
            two.mkdir(parents=True)
            (two / "prepass.json").touch()
            with self.assertRaises(ValueError):
                checkpoint(base, "haven")

    def test_incomplete_or_stale_input_pack_fails(self):
        snap = SimpleNamespace(slug="haven", tiles={"1_1": {"sha256": "abc"}})
        with self.assertRaises(ValueError):
            verify_sources(snap, {})
        with self.assertRaises(ValueError):
            verify_sources(snap, {"haven/1_1.ktile": {"slug": "haven", "source_sha256": "xyz"}})

    def test_each_changed_site_has_a_local_page(self):
        note = dict(kind="gable", center_m=[20.3, 30.1], models=["hall"], uid="b/0",
                    bounds_m=[1, 2, 3, 4, 5, 6], before={"slabs": []},
                    after={"slabs": [], "deck_area_m2": 0})
        rows, pages = _rows("rondo", {"7_8": [note] * 13})
        self.assertEqual(13, len({row["comparison"] for row in rows}))
        for row in rows:
            path, anchor = row["comparison"].split("#")
            self.assertEqual("7_8", pages[path.removeprefix("rondo/")][int(anchor)].owner)

    def test_coverage_injection_cannot_close_the_script(self):
        with TemporaryDirectory() as root:
            render_index(Path(root), [{"x": "</script><img>"}])
            content = (Path(root) / "coverage.html").read_text()
            self.assertNotIn("</script><img>", content)
            self.assertNotIn("__COVERAGE__", content)

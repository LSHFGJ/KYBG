from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from atlas import checkpoint
from publish import verify_sources
from review import _rows, _unresolved, render_index, review_map, roof_findings, surface_rows


class WorkflowTests(unittest.TestCase):
    def test_a_template_match_alone_is_not_a_measured_coastal_error(self):
        part = dict(tile="4_4", uid="a", models=["Kiki_Coastal_01"],
                    proposal="coastal_roof", pivots_m=[4, 4, 6, 6], checks=[])
        flagged = dict(part, uid="b", checks=["mixed_warehouse"])
        rows = list(_unresolved({"slug": "deston", "source_stats": {}}, [part, flagged], set()))
        self.assertEqual(["context", "review"], [row["status"] for row in rows])
        self.assertNotIn("template not applied", rows[0]["reason"])

    def test_sheet_findings_and_sample_counts_reach_the_review(self):
        manifest = dict(slug="sanhok", source_stats={}, extent_m=[0, 256])
        snap = SimpleNamespace(slug="sanhok", manifest=manifest, jobs={}, tiles={}, source=None)
        lead = dict(kind="sheet coverage", tile="0_1", uid="panel", status="review")
        step = dict(kind="road step", tile="2_3", uid="road", status="review")
        survey = dict(checked=0, leads=[], sheets=dict(checked=17, cells=12, leads=[lead]),
                      roads=dict(rings=6, checked=3, leads=[step]))
        with TemporaryDirectory() as root:
            folder = Path(root)
            (folder / "inspection.json").write_text("[]")
            data = review_map(snap, folder, {}, workers=1, survey=survey)
            self.assertCountEqual([step, lead], data["findings"])
            self.assertEqual((6, 3), (data["road_rings"], data["road_checked"]))
            self.assertEqual((17, 12), (data["sheet_checked"], data["sheet_cells"]))

    def test_ancillary_placements_do_not_hide_buildings_in_the_review_queue(self):
        evidence = dict(kind="surface gap", tile="0_0", uid="a", status="review",
                        reason="No surface.", model="Heaven_Billboard04")
        first, = surface_rows([], [evidence])
        self.assertEqual("context", first["status"])
        self.assertEqual("review", evidence["status"])
        part = dict(tile="0_0", uid="a", models=["SM_Ruins_Bridge_line"],
                    pivots_m=[1, 2, 3, 4], checks=["bridge_without_deck"])
        mixed = dict(part, uid="b", models=["SM_Ruins_Bridge_line", "Bridge01"])
        rows = list(_unresolved({"slug": "paramo", "source_stats": {}}, [part, mixed], set()))
        self.assertEqual(["context", "review"], [row["status"] for row in rows])

    def test_local_surface_evidence_merges_only_the_same_placement(self):
        measured = dict(kind="surface gap", tile="3_2", uid="a", status="review",
                        reason="No faces.", model="House", profile={"cells": "xx"})
        duplicate = dict(measured, kind="roof sample", reason="No roof.")
        nearby = dict(duplicate, uid="b")
        samples = [duplicate, nearby]
        rows = list(surface_rows(samples, [measured]))
        self.assertEqual(["a", "b"], [r["uid"] for r in rows])
        self.assertIn("No roof.", rows[0]["reason"])
        self.assertEqual("surface gap", rows[0]["kind"])
        self.assertEqual("roof sample", duplicate["kind"])
        self.assertEqual("No faces.", measured["reason"])

    def test_new_surface_conflict_is_visible_even_after_a_repair(self):
        changed = dict(kind="gable", tile="0_1", uid="a", status="revised",
                       comparison="map/0_1/compare.html#0")
        unexplained = dict(kind="surface high", tile="0_1", uid="a", status="review")
        first, second = list(surface_rows([changed], [unexplained]))
        self.assertEqual("revised", first["status"])
        self.assertEqual("review", second["status"])
        self.assertEqual(first["comparison"], second["comparison"])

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

    def test_slab_repairs_open_in_section_without_hiding_other_silhouettes(self):
        note = dict(center_m=[20.3, 30.1], models=["shop"], uid="b/0",
                    bounds_m=[1, 2, 3, 4, 5, 6], before={"slabs": [0, 1]},
                    after={"slabs": [0], "deck_area_m2": 0})
        kinds = ["attic_floor", "commercial_attic", "shared_slab", "port", "gable", "winter_span"]
        _, pages = _rows("vikendi", {"2_3": [dict(note, kind=k) for k in kinds]})
        self.assertEqual([True]*3+[False]*3, [s.section for s in pages["2_3_0/compare.html"]])

    def test_coverage_injection_cannot_close_the_script(self):
        with TemporaryDirectory() as root:
            render_index(Path(root), [{"x": "</script><img>"}])
            content = (Path(root) / "coverage.html").read_text()
            self.assertNotIn("</script><img>", content)
            self.assertNotIn("__COVERAGE__", content)

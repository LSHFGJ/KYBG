"""Replay and review joins are spatial leads, never inferred player identities."""
import json
from types import SimpleNamespace
import unittest

import observed


UID = "1_0/b/11"
OWNER = "2_0"
SHAPE = "M0 0H60V10H0Z M5 2H9V8H5Z"
PORCH = "M53 10H59V13H53Z"


def placement(uid, x, z):
    # Reflect local east into world south and local south into world east.
    return uid, ["hall", 0, 1, 1, 0, x, z, 12, 0]


def scene(*instances):
    model = dict(name="Hall", outline=SHAPE, roof=[[PORCH, .8]], bbox=[0, 0, -1, 60, 13, 8])
    job = dict(instances=instances, families=[])
    return SimpleNamespace(slug="erangel", models={"hall": model}, jobs={OWNER: job})


def finding(uid=UID, *, kind="surface gap", status="review"):
    return dict(tile=OWNER, uid=uid, status=status, kind=kind, model="Hall",
                x=105, z=230, reason="candidate")


def review(*items):
    return dict(slug="erangel", tiles=1, findings=list(items))


def sample(x, z, *, source="position"):
    return dict(east_up_south_m=[x, 15, z], match_ms=5000, source=source, actor_type="user",
                surface=dict(height_m=12, role=2, floor=0, residual_m=2.1),
                overhead=dict(role=3, floor=1, clearance_m=5))


def audit(*events):
    area = dict(reason="above_surface", west_m=100, north_m=200, observations=list(events))
    return dict(map="erangel", variant="exact_zstd", player_reference_m=.9,
                flagged_observations=len(events), review_areas=[area] if events else [],
                coverage_gaps=[sample(101, 201)], uncovered_observations=1)


class ObservedTest(unittest.TestCase):
    def setUp(self):
        self.snapshot = scene(placement(UID, 100, 200))

    def test_uses_actual_point_and_mirrored_outline_with_hole_and_roof_extension(self):
        data = audit(sample(101, 201), sample(105, 207), sample(112, 256), sample(110, 225))
        result = observed.correlate(self.snapshot, review(finding()), data)
        # The two ends are both outside a 20 m radius of the finding centre.
        self.assertEqual(4, result["flagged_observations"])
        self.assertEqual(2, result["matched_observations"])
        self.assertEqual(1, result["matched_areas"])
        self.assertEqual([0, 2], [r["point_index"] for r in result["matches"]])
        member, = result["matches"][1]["placements"]
        self.assertEqual((UID, OWNER), (member["uid"], member["tile"]))
        self.assertEqual([56, 12], member["local_xz_m"])
        self.assertEqual([11, 20], member["source_span_m"])

    def test_preserves_multiple_findings_layers_and_events_without_double_counting(self):
        above = "2_0/b/1"
        snapshot = scene(placement(UID, 100, 200), placement(above, 100, 200))
        snapshot.jobs[OWNER]["instances"][1][1][7] = 40
        report = review(finding(), finding(kind="floor coverage"), finding(above),
                        finding(status="revised"), finding(status="context"))
        first = dict(sample(101, 201), account_id="private", player="private")
        first["surface"]["name"] = "private"
        result = observed.correlate(snapshot, report, audit(first, sample(101, 201, source="interaction")))
        self.assertEqual(3, result["review_findings"])
        self.assertEqual(2, result["matched_observations"])
        self.assertEqual(2, result["matched_placements"])
        self.assertEqual(1, result["matched_areas"])
        self.assertNotIn("private", json.dumps(result))
        a, b = result["matches"]
        self.assertEqual(("position", "interaction"), (a["source"], b["source"]))
        self.assertEqual(2.1, a["surface"]["residual_m"])
        self.assertEqual(1, a["overhead"]["floor"])
        self.assertEqual([0, 1], a["placements"][0]["finding_indices"])
        self.assertEqual([39, 48], a["placements"][1]["source_span_m"])

    def test_family_matches_its_non_anchor_member_without_filling_the_gap(self):
        other = "2_0/b/22"
        snapshot = scene(placement(UID, 100, 200), placement(other, 130, 200))
        snapshot.jobs[OWNER]["families"] = [[other, UID]]
        data = audit(sample(131, 201), sample(120, 201))
        result = observed.correlate(snapshot, review(finding(kind="family")), data)
        match, = result["matches"]
        part, = match["placements"]
        self.assertEqual(other, part["uid"])
        self.assertEqual(["family"], part["kinds"])

    def test_no_support_and_door_are_not_coverage_gaps_or_inferred_players(self):
        event = dict(east_up_south_m=[101, 15, 201], source="door", match_ms=0)
        data = audit(event)
        data["review_areas"][0]["reason"] = "no_support"
        result = observed.correlate(self.snapshot, review(finding()), data)
        self.assertEqual(1, result["uncovered_observations"])
        match, = result["matches"]
        self.assertEqual(("door", "no_support"), (match["source"], match["reason"]))
        self.assertNotIn("surface", match)
        self.assertNotIn("actor_type", match)

    def test_unprojected_and_empty_reports_are_explicit(self):
        self.snapshot.jobs[OWNER]["instances"][0][1][2] = 0
        report = review(finding(), finding("2_0/deck/1-2", kind="road step"))
        result = observed.correlate(self.snapshot, report, audit())
        self.assertEqual([], result["matches"])
        self.assertEqual(0, result["matched_observations"])
        self.assertEqual([0, 1], result["unprojected_findings"])

    def test_reject_mismatched_maps_and_broken_observation_lists(self):
        data = audit(sample(101, 201))
        for invalid in (dict(data, map="haven"), dict(data, flagged_observations=2),
                        audit(sample(float("nan"), 201)), audit(sample(101, 201, source="unknown"))):
            with self.assertRaises(ValueError):
                observed.correlate(self.snapshot, review(finding()), invalid)
        with self.assertRaises(ValueError):
            observed.correlate(self.snapshot, dict(review(finding()), slug="haven"), data)

    def test_two_areas_for_the_same_cell_and_multiple_samples_do_not_multiply_sites(self):
        snapshot = scene(placement(UID, 100, 200), placement("2_0/b/2", 102, 200))
        data = audit(sample(104, 201), sample(104, 201))
        data["review_areas"].append(dict(data["review_areas"][0], reason="below_surface"))
        data["flagged_observations"] = 4
        report = review(finding(), finding("2_0/b/2"))
        result = observed.correlate(snapshot, report, data)
        self.assertEqual(4, result["matched_observations"])
        self.assertEqual(2, result["matched_areas"])
        self.assertEqual(1, result["matched_cells"])
        self.assertEqual([{"model": "Hall", "placements": 2, "observations": 4}], result["repeated_models"])

    def test_neither_nearby_points_nor_missing_geometry_count_as_support(self):
        report = review(finding())
        result = observed.correlate(self.snapshot, report, audit(sample(105, 207)))
        self.assertEqual([], result["matches"])
        self.assertEqual([], result["unprojected_findings"])
        self.snapshot.models["hall"].update(roof=None, outline="")
        result = observed.correlate(self.snapshot, report, audit(sample(101, 201)))
        self.assertEqual([0], result["unprojected_findings"])

    def test_reject_inconsistent_maps_or_coverage_and_avoid_copying_arbitrary_text(self):
        report = review(finding())
        with self.assertRaises(ValueError):
            observed.correlate(self.snapshot, dict(report, tiles=2), audit())
        with self.assertRaises(ValueError):
            observed.correlate(self.snapshot, report, dict(audit(), uncovered_observations=0))
        with self.assertRaises(ValueError):
            observed.correlate(self.snapshot, report, audit(dict(sample(101, 201), actor_type="private")))
        with self.assertRaises(ValueError):
            observed.correlate(self.snapshot, report, audit(dict(sample(101, 201), surface=None)))

    def test_door_on_wall_boundary_is_marked_separately(self):
        data = audit(sample(100, 201, source="door"), sample(100, 201))
        match, = observed.correlate(self.snapshot, review(finding()), data)["matches"]
        self.assertEqual("door", match["source"])
        self.assertTrue(match["placements"][0]["on_boundary"])

    def test_sheet_patch_finds_actual_members_across_owners(self):
        from test_roof_sheets import scene as sheet_scene
        from roof_sheets import inspect_sheets

        snapshot, scan = sheet_scene()
        snapshot.slug = "erangel"
        lead, = inspect_sheets(snapshot, scan)["leads"]
        report = dict(review(lead), tiles=2)
        # Each row belongs to a different tile. The patch anchor is only one sheet.
        result = observed.correlate(snapshot, report, audit(sample(-1, -3), sample(5, -1), sample(7, -1)))
        a, b = result["matches"]
        self.assertEqual(("1_1", "0_1"), (a["placements"][0]["tile"], b["placements"][0]["tile"]))
        self.assertEqual(["0", "7"], [m["placements"][0]["uid"] for m in (a, b)])
        self.assertEqual(1, result["review_findings"])
        self.assertEqual([], result["unprojected_findings"])

    def test_patch_without_coordinates_cannot_be_silently_replaced_by_its_anchor(self):
        from test_roof_sheets import scene as sheet_scene
        from roof_sheets import inspect_sheets

        snapshot, scan = sheet_scene()
        snapshot.slug = "erangel"
        lead, = inspect_sheets(snapshot, scan)["leads"]
        report = dict(review(lead), tiles=2)
        del lead["profile"]
        result = observed.correlate(snapshot, report, audit(sample(5, -1)))
        self.assertEqual([0], result["unprojected_findings"])
        self.assertEqual([], result["matches"])

    def test_small_invertible_placements_are_still_testable(self):
        row = self.snapshot.jobs[OWNER]["instances"][0][1]
        row[1:5] = [0, .25, -.173, 0]
        result = observed.correlate(self.snapshot, review(finding()), audit(sample(99.827, 200.5)))
        event, = result["matches"]
        self.assertEqual([2., 1.], event["placements"][0]["local_xz_m"])
        row[1:5] = [.09, 0, 0, 0]
        result = observed.correlate(self.snapshot, review(finding()), audit(sample(100, 200)))
        self.assertEqual([], result["matches"])
        self.assertEqual([0], result["unprojected_findings"])

    def test_sheet_patch_must_share_the_source_grid_and_anchor(self):
        from test_roof_sheets import scene as sheet_scene
        from roof_sheets import inspect_sheets

        snapshot, scan = sheet_scene()
        snapshot.slug = "erangel"
        lead, = inspect_sheets(snapshot, scan)["leads"]
        for record in (dict(lead, uid="foreign"), dict(lead, x=lead["x"]+.5)):
            with self.assertRaises(ValueError):
                observed.correlate(snapshot, dict(review(record), tiles=2), audit())

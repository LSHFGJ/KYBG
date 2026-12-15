"""Small roof sheets can collectively describe a roof that lacks a building."""
from types import SimpleNamespace
import unittest

import numpy as np

from highpoints import SurfaceScan
from roof_sheets import inspect_sheets


def scene():
    terrain = np.full((12, 14), -15.)
    field = SimpleNamespace(origin=(-10., -8.), step=2., heights=terrain, surface=terrain+7)
    path = "M0 0H2V2H0Z"
    model = dict(name="Village_Roof_Sheet_02", kind="roof",
                 outline=path, bbox=[0, 0, 0, 2, 2, .2])
    jobs = {"0_1": {"instances": []}, "1_1": {"instances": []}}
    for i in range(8):
        key = "0_1" if i % 2 else "1_1"
        row = ["m", -1, 0, 0, 1, 2*(i//2), -4+2*(i%2), -8.2, 0]
        jobs[key]["instances"].append((str(i), row))
    snapshot = SimpleNamespace(field=field, jobs=jobs, models={"m": model})
    scan = SurfaceScan(field)
    scan.top.fill(-13.)
    return snapshot, scan


class RoofSheetTest(unittest.TestCase):
    def test_dock_sheet_evidence_includes_beams_owned_by_another_tile(self):
        data, scan = scene()
        data.slug = "sanhok"
        data.models["m"]["name"] = "BM_DES_Dock_Roof"
        data.models["beam"] = dict(name="SM_DES_FloorMetalBeam_400_01", kind="structure",
                                   outline="M0 0H8V4H0Z", bbox=[0, 0, 0, 8, 4, 2])
        data.jobs["2_1"] = dict(instances=[("other", ["beam", 1, 0, 0, 1, -2, -4, -12, 0])])
        lead, = inspect_sheets(data, scan)["leads"]
        self.assertIn("other", lead["reason"])
        self.assertIn("unconfirmed", lead["reason"])

    def test_coherent_gap_across_owners_includes_a_missing_face(self):
        data, scan = scene()
        scan.top[2, 4] = -np.inf
        result = inspect_sheets(data, scan)
        self.assertEqual((8, 8), (result["checked"], result["cells"]))
        self.assertEqual(1, len(result["leads"]))
        lead = result["leads"][0]
        self.assertEqual("sheet coverage", lead["kind"])
        self.assertEqual((4, 2), (lead["profile"]["width"], lead["profile"]["height"]))
        self.assertEqual("x-------", lead["profile"]["cells"])
        self.assertEqual(32, lead["area_m2"])
        self.assertIn(lead["uid"], dict(data.jobs[lead["tile"]]["instances"]))

    def test_split_patches_and_repeated_geometry_are_not_combined(self):
        data, scan = scene()
        rows = data.jobs["0_1"]["instances"]
        for _, row in rows:
            row[6] += 6
        rows.extend(rows.copy())
        result = inspect_sheets(data, scan)
        self.assertEqual(8, result["cells"])
        self.assertFalse(result["leads"])

    def test_solid_above_or_below_within_one_level_is_not_a_missing_sheet(self):
        data, scan = scene()
        for height in [-8, -5, -10]:
            scan.top.fill(height)
            self.assertFalse(inspect_sheets(data, scan)["leads"])

    def test_no_evidence_from_props_underground_or_degenerate_placements(self):
        data, scan = scene()
        for name in ["Roof_Ladder", "Roof_Deco_01", "RoofPillar", "Bridge_Roof_Support"]:
            data.models["m"]["name"] = name
            self.assertEqual(0, inspect_sheets(data, scan)["checked"])
        data, scan = scene()
        data.field.heights.fill(-8.2)
        self.assertEqual(0, inspect_sheets(data, scan)["cells"])
        data, scan = scene()
        for job in data.jobs.values():
            for _, row in job["instances"]:
                row[1] = 0
        self.assertEqual(0, inspect_sheets(data, scan)["checked"])

    def test_an_unrelated_peak_is_not_evidence_of_a_missing_roof(self):
        data, scan = scene()
        data.field.surface.fill(20.)
        self.assertEqual(0, inspect_sheets(data, scan)["cells"])

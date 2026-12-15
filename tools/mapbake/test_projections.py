import unittest
from types import SimpleNamespace

import numpy as np

from highpoints import SurfaceScan
from projections import measure, projection, inspect_surfaces


def scene(name="Boathouse"):
    shape = (8, 8)
    field = SimpleNamespace(origin=(-4., -6.), step=2.,
                            heights=np.zeros(shape), surface=np.full(shape, 9.))
    path = "M0 0H12V12H0Z M4 4V8H8V4Z"
    model = dict(name=name, kind="building", bbox=[0, 0, 0, 12, 12, 9],
                 roof=[[path, .8]], outline=path)
    placement = ["a", 0, -1, 1, 0, -2, 8, 0]
    jobs = {"0_0": {"instances": [["id", placement]]}}
    return SimpleNamespace(models={"a": model}, jobs=jobs, field=field), SurfaceScan(field)


class ProjectionTest(unittest.TestCase):
    def test_crossing_must_have_a_local_deck(self):
        snapshot, scan = scene("River_Bridge_01")
        scan.decks[0] = 9
        scan.roofs.fill(9)
        scan.top.fill(9)
        res = inspect_surfaces(snapshot, scan)
        self.assertEqual(1, res["checked"])
        self.assertEqual("deck coverage", res["leads"][0]["kind"])
        scan.decks.fill(9)
        self.assertFalse(inspect_surfaces(snapshot, scan)["leads"])
        scan.decks.fill(-100)
        self.assertEqual(1, len(inspect_surfaces(snapshot, scan)["leads"]))

    def test_rotated_footprint_excludes_courtyard_and_reports_partial_absence(self):
        snapshot, scan = scene()
        scan.top[1:4, :] = 9.
        scan.roofs[1:4, :] = 9.
        result = inspect_surfaces(snapshot, scan)
        self.assertEqual(32, result["cells"])
        lead, = result["leads"]
        self.assertEqual("surface gap", lead["kind"])
        self.assertEqual(64, lead["area_m2"])
        profile = lead["profile"]
        self.assertEqual((6, 6), (profile["width"], profile["height"]))
        self.assertEqual(16, profile["cells"].count("x"))
        self.assertEqual("==..==", profile["cells"][12:18])
        self.assertEqual("xx..xx", profile["cells"][18:24])

    def test_respects_independent_peak_and_ground_evidence(self):
        snapshot, scan = scene()
        snapshot.field.surface[:4, :] = 16.
        snapshot.field.heights[4:, :] = 9.
        self.assertEqual(0, inspect_surfaces(snapshot, scan)["checked"])
        snapshot.field.surface.fill(9.)
        self.assertEqual(16, inspect_surfaces(snapshot, scan)["cells"])

    def test_full_pitched_roof_and_minor_edges_do_not_trigger_missing_coverage(self):
        snapshot, scan = scene()
        scan.top.fill(9.)
        scan.top[1:4, :] = 5.
        scan.roofs[:] = scan.top
        self.assertFalse(inspect_surfaces(snapshot, scan)["leads"])
        scan.top[1:4, :] = 14.
        lead, = inspect_surfaces(snapshot, scan)["leads"]
        self.assertEqual("surface high", lead["kind"])
        self.assertEqual(16, lead["profile"]["cells"].count("+"))

    def test_source_roof_without_storey_cuts_can_reveal_a_low_slab(self):
        snapshot, scan = scene()
        scan.top.fill(5.)
        lead, = inspect_surfaces(snapshot, scan)["leads"]
        self.assertEqual("surface low", lead["kind"])
        self.assertEqual(32, lead["profile"]["cells"].count("-"))
        scan.top.fill(9.)
        self.assertFalse(inspect_surfaces(snapshot, scan)["leads"])

    def test_ignore_singular_and_unprojected_models(self):
        snapshot, scan = scene()
        m = snapshot.models["a"]
        self.assertIsNone(projection(dict(m, roof=[])))
        self.assertIsNone(measure(["a", 1, 0, 1, 0, 0, 0, 0], projection(m), snapshot.field))
        self.assertIsNone(measure(["a", 1, 0, 0, 1, 200, 100, 0], projection(m), snapshot.field))

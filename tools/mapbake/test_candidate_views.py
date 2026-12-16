"""Review cameras show sampled conflicts without turning them into repairs."""
import unittest
from types import SimpleNamespace

from candidate_views import link_views


class CandidateViewsTest(unittest.TestCase):
    def setUp(self):
        self.snap = SimpleNamespace(
            slug="rondo", jobs={"2_4": {"instances": [["3_4/b/18", ["ab", 1, 0, 0, 1, 761, 1054, 11]]]}},
            models={"ab": {"bbox": [-8, -10, -4, 8, 10, 8]}},
            field=SimpleNamespace(sample=lambda x, z: 8.))
        self.finding = dict(tile="2_4", uid="3_4/b/18", x=761.1, z=1054., status="review",
                            kind="floor coverage", plates_m=[7., 15.5], unmatched_m=[15.5])

    def test_section_keeps_the_geometry_owner_and_measured_levels(self):
        leads = [self.finding, dict(self.finding, kind="road step", levels_m=[19., 29.]),
                 dict(self.finding, status="context"), dict(self.finding, comparison="keep")]
        pages = link_views(self.snap, leads, page_size=8)
        self.assertEqual(1, len(pages))
        (name, sites), = pages.items()
        self.assertEqual("2_4", sites[0].owner)
        self.assertTrue(sites[0].section)
        self.assertIn("Review", sites[0].title)
        self.assertEqual(24, sites[1].center[1])
        self.assertFalse(sites[1].section)
        self.assertEqual(f"rondo/{name}#1", leads[1]["comparison"])
        self.assertEqual("review", leads[0]["status"])
        self.assertNotIn("comparison", leads[2])
        self.assertEqual("keep", leads[3]["comparison"])

    def test_repeated_views_share_one_slot_and_pages_are_bounded(self):
        leads = [dict(self.finding, x=x) for x in (760, 760, 761, 762)]
        pages = link_views(self.snap, leads, page_size=2)
        self.assertEqual([2, 1], sorted(map(len, pages.values()), reverse=True))
        self.assertEqual(leads[0]["comparison"], leads[1]["comparison"])
        self.assertTrue(leads[-1]["comparison"].endswith("#0"))

    def test_no_invented_location_for_missing_records(self):
        rows = [dict(self.finding, tile="unknown"), dict(self.finding, x=None)]
        self.assertEqual({}, link_views(self.snap, rows, page_size=8))
        self.assertFalse(any("comparison" in r for r in rows))

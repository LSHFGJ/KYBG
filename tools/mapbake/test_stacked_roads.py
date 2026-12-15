import unittest
from collections import defaultdict

import numpy as np
from shapely.geometry import Polygon

from deck_joints import footprint
from forms import prism
from rebuild import _report
import stacked_roads as roads


RING = [[1534.29, 3834.74], [1516.77, 3850.63], [1521.72, 3856.15],
        [1526.72, 3861.85], [1536.21, 3873.02], [1554.4, 3857.89],
        [1544.59, 3846.35], [1539.41, 3840.45], [1534.29, 3834.74]]


def panels():
    first = Polygon([RING[0], RING[1], (1506.8, 3839.81), (1524.1, 3823.67)])
    last = Polygon([RING[4], RING[5], (1564.15, 3869.82), (1545.74, 3884.67)])
    return {"5_15": prism(Polygon(RING), bottom=28.42, top=28.8),
            "5_14": prism(first, bottom=8.02, top=8.4),
            "6_15": prism(last, bottom=8.02, top=8.4)}


class RoadTests(unittest.TestCase):
    def test_both_contacts_are_required_in_both_views(self):
        self.assertIsNotNone(roads.match([RING], panels(), panels()))
        self.assertIsNone(roads.match([RING, RING], panels(), panels()))
        for name in panels():
            changed = panels()
            changed[name] = changed[name]+[0., 2., 0.]
            self.assertIsNone(roads.match([RING], changed, panels()))
            self.assertIsNone(roads.match([RING], panels(), changed))
        self.assertIsNone(roads.match([RING], {}, panels()))
        shifted = np.asarray(RING)+[1., 0.]
        self.assertIsNone(roads.match([shifted], panels(), panels()))

    def test_move_the_middle_panel_once_and_offer_it_to_the_other_owner(self):
        section = roads.match([RING], panels(), panels())
        current = {"deck_0": panels()["5_14"]}
        self.assertIs(section.sources("5_15", current), current)
        seen = section.sources("6_14", current)
        self.assertTrue(np.allclose(footprint(seen["deck_0"], 8.4).area,
                        Polygon(RING).area+footprint(panels()["5_14"], 8.4).area, atol=.01))
        edits = set(), [], defaultdict(list), []
        self.assertEqual([], section.relocate(edits, _report))
        _, notes, changes, horizons = edits
        self.assertEqual(1, len(notes))
        self.assertEqual("lower_road", notes[0]["kind"])
        self.assertEqual(28.8, notes[0]["before"]["top_m"])
        self.assertEqual(8.4, notes[0]["after"]["top_m"])
        new, = changes["deck_0"]
        self.assertLess(footprint(new, 8.4).symmetric_difference(Polygon(RING)).area, .02)
        self.assertAlmostEqual(float(new[:, :, 1].min()), 8.02, places=3)
        np.testing.assert_array_equal(new, horizons[0][1]["deck_0"])

    def test_an_incomplete_rebuild_cannot_be_published(self):
        edits = {"6_14": [{"kind": "minor_span"}, {"kind": "long_span"}],
                 "5_15": [{"kind": "lower_road"}]}
        roads.confirm(True, edits)
        with self.assertRaises(ValueError):
            roads.confirm(True, {"5_15": edits["5_15"]})
        with self.assertRaises(ValueError):
            roads.confirm(True, {"6_14": edits["6_14"]})
        roads.confirm(False, {})

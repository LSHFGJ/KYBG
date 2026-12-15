import unittest
from collections import defaultdict
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from shapely.geometry import box

from deck_joints import footprint
from forms import prism
from rebuild import _report
import road_grades as roads


class HeightMap:
    def __init__(self, peak):
        self.peak = peak

    def sample(self, x, z, *, raw=False):
        return self.peak if raw else 4.


def case(old=None):
    left, middle, right = [box(0, z, 10, z+6) for z in (0, 6, 12)]
    near = {"1_1": prism(left, bottom=4.62, top=5.),
            "1_2": prism(right, bottom=4.62, top=5.)}
    if old is not None:
        raised = prism(middle, bottom=old-.38, top=old)
        near["1_1"] = np.concatenate([near["1_1"], raised])
    jobs = {"1_1": {"decks": [list(p.exterior.coords) for p in (left, middle)]},
            "1_2": {"decks": [list(right.exterior.coords)]}}
    scene = SimpleNamespace(jobs=jobs, field=HeightMap(old or 5.), slug="sample",
                            detail=lambda k: {"deck_0": near[k]})
    far = {"City_"+key: v.copy() for key, v in near.items()}
    link = roads.Panel("1_1", 1, old, site=(5., 9., 60.))
    run = (5., [roads.Panel("1_1", 0, 5.), link, roads.Panel("1_2", 0, 5.)])
    return scene, far, run


def prepare(scene, far, run):
    with patch.dict(roads.RUNS, sample=[run]), patch.object(roads, "read_mesh", side_effect=lambda b: b):
        return roads.prepare(scene, far)


class RoadTests(unittest.TestCase):
    def test_intervening_spike_is_rebased_in_both_views_without_changing_its_neighbours(self):
        scene, far, run = case(13.)
        original = scene.detail("1_1")["deck_0"].copy()
        schedule = prepare(scene, far, run)
        self.assertEqual({"1_1"}, set(schedule))
        edits = set(), [], defaultdict(list), []
        rings = scene.jobs["1_1"]["decks"]
        keep = roads.apply(rings, schedule["1_1"], edits, report=_report)
        self.assertEqual([rings[0]], keep)
        _, notes, changes, far = edits
        self.assertEqual("1_1/deck/1", notes[0]["uid"])
        self.assertEqual(13., notes[0]["before"]["top_m"])
        self.assertEqual(5., notes[0]["after"]["top_m"])
        new, = changes["deck_0"]
        np.testing.assert_array_equal(new, far[0][1]["deck_0"])
        self.assertAlmostEqual(float(new[:, :, 1].min()), 4.62, places=4)
        self.assertAlmostEqual(footprint(new, 5.).area, 60.)
        np.testing.assert_array_equal(scene.detail("1_1")["deck_0"], original)

    def test_the_raw_surface_must_support_a_missing_panel(self):
        scene, far, run = case()
        schedule = prepare(scene, far, run)
        self.assertEqual({1}, set(schedule["1_1"]))
        scene.field.peak = 3.8
        self.assertFalse(prepare(scene, far, run))

    def test_an_ambiguous_or_moved_panel_never_detaches_from_its_anchors(self):
        scene, far, run = case()
        far["City_1_2"][:, :, 1] += 6
        self.assertFalse(prepare(scene, far, run))
        scene, far, run = case()
        scene.jobs["1_2"]["decks"][0] = list(box(0, 13, 10, 19).exterior.coords)
        self.assertFalse(prepare(scene, far, run))
        scene, far, run = case()
        scene.jobs["1_1"]["decks"].reverse()
        self.assertFalse(prepare(scene, far, run))
        scene, far, run = case(13.)
        scene.detail("1_1")["deck_0"][:, :, 1] += 3.
        self.assertFalse(prepare(scene, far, run))

    def test_suppress_a_duplicate_and_leave_other_maps_untouched(self):
        scene, far, run = case()
        extra = prism(box(0, 6, 10, 12), bottom=4.62, top=5.)
        far["City_1_1"] = np.concatenate([far["City_1_1"], extra])
        self.assertFalse(prepare(scene, far, run))
        scene, far, run = case()
        scene.slug = "elsewhere"
        self.assertFalse(prepare(scene, far, run))

    def test_a_neighbouring_cap_in_the_combined_far_mesh_is_not_a_second_deck(self):
        scene, far, run = case()
        extra = prism(box(1, 6, 3, 12), bottom=4.7, top=5.02)
        far["City_1_1"] = np.concatenate([far["City_1_1"], extra])
        self.assertEqual({1}, set(prepare(scene, far, run)["1_1"]))
        scene.detail = lambda k: {"deck_0": far["City_"+k]}
        self.assertFalse(prepare(scene, far, run))

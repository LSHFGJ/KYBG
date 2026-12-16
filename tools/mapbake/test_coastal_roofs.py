import json
from pathlib import Path
import unittest

import numpy as np
from shapely.geometry import box
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key

import coastal_roofs as roofs
from forms import prism
from rebuild import _faces
from survey import heights


ROOT = Path("target/atlas-input/deston")


class Plane:
    def __init__(self, height):
        self.height = height

    def sample(self, east, south, *, raw=False):
        if not raw:
            raise AssertionError("expected the surface with buildings")
        return np.full_like(east, self.height)


def fixture():
    deck = box(-9, -13, 9, 13).union(box(-3, 13, -1, 24))
    outline = list(box(-9, -13, 9, 13).exterior.coords)
    house = dict(name="Kiki_Coastal_01", transform=[1, 0, 0, 1, 0, 0], origin_height_m=0,
                 vertical_bounds_m=[-4.51, 12.83],
                 sections=[dict(height_m=5.), dict(height_m=8.5)],
                 roof_facets=[dict(outlines=[outline])])
    old = dict(roof_2=prism(deck, bottom=12.53, top=12.85),
               slab_2=prism(deck, bottom=8.28, top=8.50),
               slab_1=prism(deck, bottom=4.78, top=5),
               wall_2=prism(box(-8, -12, -7.8, 12), bottom=8.5, top=12.83))
    return house, old


class CoastalRoofTests(unittest.TestCase):
    def test_upper_silhouette_does_not_follow_the_pier(self):
        house, old = fixture()
        new = roofs.build([house], old, Plane(0))
        points = np.array([[0, 0], [-2, 20]])
        for name, expected in (("roof_2", 12.85), ("slab_2", 8.5)):
            np.testing.assert_allclose([expected, -np.inf], heights(new[name], points))
        for name in ("slab_1", "wall_2"):
            np.testing.assert_array_equal(old[name], new[name])
        self.assertIsNone(roofs.build([house], new, Plane(0)))

    def test_require_surface_evidence_for_each_height(self):
        house, old = fixture()
        for field in (None, Plane(12.8), Plane(np.nan)):
            self.assertIsNone(roofs.build([house], old, field))
        revised = roofs.build([house], old, Plane(8.5))
        self.assertIs(old["slab_2"], revised["slab_2"])
        self.assertIsNot(old["roof_2"], revised["roof_2"])

    def test_rejects_foreign_components_and_unsupported_cuts(self):
        house, old = fixture()
        self.assertFalse(roofs.matches("erangel", [house]))
        self.assertFalse(roofs.matches("deston", [house, dict(name="OtherBuilding")]))
        self.assertFalse(roofs.matches("deston", [house, house]))
        self.assertIsNone(roofs.build([dict(house, sections=[])], old, Plane(0)))
        self.assertIsNone(roofs.build([dict(house, roof_facets=[])], old, Plane(0)))
        self.assertIsNone(roofs.build([house], dict(old, roof_1=old["roof_2"]), Plane(0)))
        supported = prism(box(-3, 13, -2, 21), bottom=8.50, top=12.83)
        self.assertIsNone(roofs.build([house], dict(old, wall_2=supported), Plane(0)))

    def test_never_flattens_a_pitched_roof(self):
        house, old = fixture()
        old["roof_2"][:, :, 1] += old["roof_2"][:, :, 0] * .15
        self.assertIsNone(roofs.build([house], old, Plane(0)))

    def test_open_cap_does_not_gain_a_ceiling(self):
        house, old = fixture()
        cap = old["roof_2"]
        old["roof_2"] = cap[cap[:, :, 1].max(axis=1) > 12.54]
        revised = roofs.build([house], old, Plane(0))["roof_2"]
        self.assertTrue((revised[:, :, 1].max(axis=1) > 12.54).all())

    def test_rejects_small_bottom_only_opening(self):
        house, old = fixture()
        cap = old["roof_2"]
        low = float(cap[:, :, 1].min())
        without_bottom = cap[cap[:, :, 1].max(axis=1) > low + roofs.GRID]
        deck = box(-9, -13, 9, 13).union(box(-3, 13, -1, 24))
        bottom = prism(deck.difference(box(0, 0, .3, .3)), bottom=low, top=low + .32)
        bottom = bottom[np.abs(bottom[:, :, 1] - low).max(axis=1) < roofs.GRID]
        old["roof_2"] = np.concatenate([without_bottom, bottom])
        self.assertIsNone(roofs.build([house], old, Plane(0)))

    def test_matching_opening_survives_replacement(self):
        house, old = fixture()
        opening = box(0, 0, .3, .3)
        deck = box(-9, -13, 9, 13).union(box(-3, 13, -1, 24)).difference(opening)
        old["roof_2"] = prism(deck, bottom=12.53, top=12.85)
        revised = roofs.build([house], old, Plane(0))
        self.assertIsNotNone(revised)
        for height in (12.53, 12.85):
            self.assertAlmostEqual(opening.area, opening.difference(
                roofs._plan(revised["roof_2"], height)).area, places=4)


@unittest.skipUnless((ROOT / "prepass.json").is_file(), "offline data unavailable")
class PlacedRoofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((ROOT / "prepass.json").read_bytes())["data"]
        cls.models = {}
        for span in data["models"]["blocks"].values():
            cls.models.update(read_slice(ROOT / "models.pack", span))
        cls.field = packed_map.open_field(ROOT, data["field"])
        cls.spans = {j["id"]: j["span"] for j in data["jobs"]}

    def isolated(self, key, uid):
        raw = packed_map.read_job(ROOT, self.spans[key])
        group = next(g for g in raw["families"] if uid in g)
        rows = [(u, r) for u, r in raw["instances"] if u in group]
        raw.update(instances=rows, families=[group], rock_outlines=[])
        data = architecture.realize(raw, self.models, bounds(parse_key(key), self.field.origin))
        body = architecture.geometry(data, self.field)
        building, = body["groups"]
        nodes = [n for n in body["nodes"] if n["group"] == building["id"]]
        return building["parts"], _faces(nodes, ([building], self.field))

    def test_conflicting_surface_and_unknown_extensions_are_left_intact(self):
        for uid in ("17_5/b/0", "10_3/b/3", "13_28/b/8"):
            parts, old = self.isolated(uid.split("/")[0], uid)
            self.assertIsNone(roofs.build(parts, old, self.field))

    def test_only_the_low_end_of_a_pair_of_projections_is_trimmed(self):
        sites = [("16_8/b/3", "roof_1", (4127.26, 2065.57), (4092.23, 2043.67)),
                 ("13_28/b/6", "roof_2", (3396.09, 7302.61), (3432.92, 7292.11))]
        for uid, cap, removed, retained in sites:
            with self.subTest(uid=uid):
                parts, old = self.isolated(uid.split("/")[0], uid)
                new = roofs.build(parts, old, self.field)
                self.assertIsNotNone(new)
                points = np.array([removed, retained])
                self.assertTrue(np.isfinite(heights(old[cap], points)).all())
                np.testing.assert_array_equal([False, True], np.isfinite(heights(new[cap], points)))
                for name in old.keys() - {cap, cap.replace("roof", "slab")}:
                    np.testing.assert_array_equal(old[name], new[name])

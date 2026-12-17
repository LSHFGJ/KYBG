"""Exercise all three placements, including both automatic floor numbering schemes."""
from copy import deepcopy
from pathlib import Path
import unittest

import numpy as np
from shapely import LineString, Polygon, box, union_all
from tiled_pipeline import architecture, checkpoints, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key

import rules
from forms import Mesh, clip_polygon
from rebuild import _city, _faces, _modified
from snapshot import families
from survey import heights


ROOT = Path("target/atlas-input/erangel")
CASES = {"11_12": (250, 8), "14_4": (648, 7), "21_9": (1781, 7)}


def isolate(raw, models, field, *, key):
    uid = f"{key}/b/{CASES[key][0]}"
    # Realize the whole job so that the engine cuts the staircase out of the upper landing.
    parts = next(ps for ps, _ in families(raw, models, "erangel") if uid in {p["key"] for p in ps})
    data = architecture.realize(raw, models, bounds(parse_key(key), field.origin))
    body = architecture.geometry(data, field)
    group, = [g for g in body["groups"] if uid in g["keys"]]
    nodes = [n for n in body["nodes"] if n["group"] == group["id"]]
    frame = Mesh(next(p for p in parts if p["key"] == uid))
    return parts, group, _faces(nodes, ([group], field)), frame


def local(frame, triangles):
    return (triangles-frame.origin) @ np.linalg.inv(frame.basis)


def footprint(item):
    result = Polygon()
    for ring in item["outlines"]:
        result = result.symmetric_difference(Polygon(ring).buffer(0))
    return result


def projected(faces):
    items = (Polygon(face[:, ::2]) for face in faces)
    return union_all([p for p in items if p.area > 1e-8])


def surface_at(faces, level):
    return projected(faces[np.all(np.abs(faces[:, :, 1]-level) < .001, axis=1)])


def contact(faces, level, area):
    # A vertical wall cuts the horizontal base along a line with zero plan area.
    below = faces[:, :, 1].min(axis=1) < level-.001
    above = faces[:, :, 1].max(axis=1) > level+.001
    length = 0.0
    for face in faces[below & above]:
        clipped = clip_polygon(face, level-face[:, 1])
        boundary = clipped[np.abs(clipped[:, 1]-level) < 1e-7, ::2]
        if len(boundary) == 2:
            length += (area & LineString(boundary)).length
    return length


def projection(faces):
    a, b, c = faces.astype(float).transpose(1, 0, 2)
    return np.abs(np.cross(b-a, c-a)[:, 1]).sum() / 4


@unittest.skipUnless((ROOT / "prepass.json").exists(), "offline data missing")
class ChapelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = checkpoints.checked(ROOT / "prepass.json")["data"]
        models = {}
        for span in data["models"]["blocks"].values():
            models.update(read_slice(ROOT / "models.pack", span))
        cls.field = packed_map.open_field(ROOT, data["field"])
        jobs = {j["id"]: j["span"] for j in data["jobs"]}
        cls.cases = {}
        for key in CASES:
            raw = packed_map.read_job(ROOT, jobs[key])
            cls.cases[key] = isolate(raw, models, cls.field, key=key)

    def revised(self, group, old):
        out = rules.replacement("chapel", group["parts"], old, group=group,
                                field=self.field, fallback=self.fail)
        self.assertIsNotNone(out)
        return out

    def test_both_source_and_normalized_records_require_the_complete_assembly(self):
        for parts, group, _, _ in self.cases.values():
            for items in (parts, group["parts"]):
                self.assertEqual("chapel", rules.special("erangel", items))
                self.assertIsNone(rules.special("sanhok", items))
                self.assertIsNone(rules.special("erangel", items[:-1]))
                altered = deepcopy(items)
                spire = next(p for p in altered if p["name"].endswith("Topper_01"))
                spire["transform"][4] += .5
                self.assertIsNone(rules.special("erangel", altered))

    def test_distinct_heights_preserve_roof_openings_and_clear_the_dome(self):
        for key, (_, group, old, frame) in self.cases.items():
            top = CASES[key][1]
            out = self.revised(group, old)
            self.assertNotIn(f"roof_{top}", out)
            roof = local(frame, out[f"roof_{top-5}"])
            points = np.array([[-9, 1.67], [-9, -1.6], [-9, 4.9], [-4.38, -.33],
                               [-4.75, 6.42], [6.9, 1.89], [-5.07, 8.39], [-1.61, -3.16]])
            sampled = heights(roof, points)
            self.assertAlmostEqual(8.19, sampled[0], delta=.03)
            self.assertTrue(np.all((6.3 < sampled[1:3]) & (sampled[1:3] < 7.1)))
            self.assertTrue(np.isneginf(sampled[3:]).all())
            self.assertLessEqual(roof[:, :, 1].max(), 8.2)
            self.assertGreater(projection(out[f"roof_{top-5}"]), 175)
            self.assertLess(projection(out[f"roof_{top-5}"]), 193)

    def test_changed_column_or_tower_section_is_rejected(self):
        parts, group, old, _ = self.cases["11_12"]
        altered = deepcopy(parts)
        column = next(p for p in altered if "ArchesColumns" in p["name"])
        column["transform"][5] += 1.25
        self.assertIsNone(rules.special("erangel", altered))
        unknown = deepcopy(group["parts"])
        spire = next(p for p in unknown if p["name"].endswith("Topper_01"))
        spire["sections"].pop()
        out = rules.replacement("chapel", unknown, old, group=group, field=self.field, fallback=self.fail)
        self.assertIsNone(out)

    def test_spire_tapers_over_the_west_tower(self):
        for key, (_, group, old, frame) in self.cases.items():
            top = CASES[key][1]
            out = self.revised(group, old)
            roof = local(frame, out[f"roof_{top-2}"]).reshape(-1, 3)
            self.assertAlmostEqual(31.48, roof[:, 1].max(), delta=.01)
            self.assertLess(roof[:, 0].max(), -12.9)
            for h, radius in ((23.62, 1.37), (27.32, .46), (28.37, .11)):
                ring = roof[np.isclose(roof[:, 1], h, atol=.005)]
                distances = np.linalg.norm(ring[:, ::2] - [-16.37, 1.53], axis=1)
                self.assertAlmostEqual(radius, distances.max(), delta=.035)
            self.assert_spire_normals(roof.reshape(-1, 3, 3))
            for j in (top, top-1):
                self.assertNotIn(f"slab_{j}", out)
                self.assertNotIn(f"wall_{j}", out)
            wall = local(frame, out[f"wall_{top-2}"])
            self.assertAlmostEqual(20.9, wall[:, :, 1].max(), delta=.015)

    def assert_spire_normals(self, roof):
        sides = roof[roof[:, :, 1].max(axis=1) > 21]
        self.assertEqual(len(sides), 42)
        a, b, c = sides.transpose(1, 0, 2)
        normal = np.cross(b-a, c-a)[:, ::2]
        radial = (a+b+c)[:, ::2]/3 - [-16.37, 1.53]
        self.assertTrue(((normal*radial).sum(axis=1) > 0).all())

    def test_stair_access_and_lower_walls_survive_without_full_width_plates(self):
        for key, (_, group, old, frame) in self.cases.items():
            top = CASES[key][1]
            out = self.revised(group, old)
            for i in (top-6, top-5):
                slab = f"slab_{i}"
                self.assertGreater(projection(old[slab]), 446)
                self.assertLess(projection(out[slab]), 120)
                self.assertGreater(projection(out[slab]), 50)
                west = np.array([[-14, -3], [-16, 1.5], [-18, 3]])
                np.testing.assert_allclose(heights(local(frame, out[slab]), west),
                                           heights(local(frame, old[slab]), west), atol=.01)
                self.assertAlmostEqual(local(frame, out[slab])[:, :, 0].max(), -12.1, delta=.002)
            for i in (top-7, top-4, top-3):
                for role in ("slab", "wall"):
                    name = f"{role}_{i}"
                    np.testing.assert_array_equal(old[name], out[name])
            for name in (f"wall_{top-5}", f"wall_{top-2}"):
                lower = old[name][old[name][:, :, 1].max(axis=1) < frame.origin[1] + 6.34]
                np.testing.assert_array_equal(lower, out[name][:len(lower)])
            for name, faces in out.items():
                if name in old and np.array_equal(faces, old[name]):
                    continue
                a, b, c = faces.transpose(1, 0, 2)
                self.assertTrue(np.isfinite(faces).all())
                self.assertTrue(np.any(np.cross(b-a, c-a), axis=1).all(), name)

    def test_supports_connect_both_ends_without_closing_the_centre(self):
        for key, (_, group, old, frame) in self.cases.items():
            top = CASES[key][1]
            out = self.revised(group, old)
            slab = local(frame, out[f"slab_{top-4}"])
            wall = local(frame, out[f"wall_{top-5}"])
            underside = slab[:, :, 1].min()
            # Contact at the top and base of each separate support ring.
            for base, end in ((7.67, box(-22, -7, -12, 7)), (6.5, box(1, -7, 13, 7))):
                cap = surface_at(wall, underside) & end
                self.assertGreater((cap & surface_at(slab, underside)).area, 5)
                seat = surface_at(wall, base) & end
                self.assertGreater(contact(wall, base, seat), .10)
                self.assertFalse(cap.contains(end.centroid))

    def test_projected_panels_fit_the_authored_footprint(self):
        for key, (_, group, old, frame) in self.cases.items():
            out = self.revised(group, old)
            top = CASES[key][1]
            parts = {p["name"].removeprefix("SM_Baltic_Church_"): p for p in group["parts"]}
            facets = [fc for n in ("02", "RoofWooden_01") for fc in parts[n]["roof_facets"]]
            wanted = union_all([footprint(fc) for fc in facets])
            for name in ("01_on01", "01_on02"):
                wanted -= footprint(parts[name]).convex_hull
            actual = projected(out[f"roof_{top-5}"])
            self.assertLess(actual.symmetric_difference(wanted).area, .2)
            self.assertFalse(actual.is_empty)

    def test_attached_stairs_keep_their_original_opening(self):
        for key, (_, group, old, frame) in self.cases.items():
            top = CASES[key][1]
            out = self.revised(group, old)
            stairs = f"stair_{top-7}"
            np.testing.assert_array_equal(old[stairs], out[stairs])
            self.assertEqual(len(out[stairs]), 156)
            slab = f"slab_{top-5}"
            before = projected(local(frame, old[slab])) & box(-22, -7, -12.1, 11)
            after = projected(local(frame, out[slab]))
            self.assertAlmostEqual(before.area, 60.91, delta=.04)
            self.assertLess(before.symmetric_difference(after).area, .015)
            closed = {**old, slab: old[slab].copy()}
            closed[slab][:, :, 0] += 2
            self.assertIsNone(rules.replacement("chapel", group["parts"], closed, group=group,
                                                field=self.field, fallback=self.fail))

    def test_the_distant_view_reuses_the_separate_dome_without_changing_detail(self):
        data = checkpoints.checked(ROOT / "prepass.json")["data"]
        models = {}
        for span in data["models"]["blocks"].values():
            models.update(read_slice(ROOT / "models.pack", span))
        jobs = {j["id"]: j["span"] for j in data["jobs"]}
        for cell, number in (("11_12", 261), ("14_4", 655), ("21_9", 1794)):
            uid = f"{cell}/b/{number}"
            raw = packed_map.read_job(ROOT, jobs[cell])
            self.assertIn([uid], raw["families"])
            selected = dict(raw, families=[[uid]], rock_outlines=[],
                            instances=[r for r in raw["instances"] if r[0] == uid])
            record = architecture.realize(selected, models, bounds(parse_key(cell), self.field.origin))
            body = architecture.geometry(record, self.field)
            self.check_dome(body)

    def check_dome(self, body):
        groups = body["groups"]
        parts = groups[0]["parts"]
        self.assertFalse(len(_city([], groups, self.field)))
        self.assertEqual("overview_roof", rules.special("erangel", parts))
        self.assertIsNone(rules.special("erangel", [dict(parts[0], key="unknown")]))
        self.assertIsNone(rules.special("miramar", parts))
        context = groups, self.field
        removed, notes, fresh, distant = _modified(body, context, [], slug="erangel")
        self.assertFalse(removed or fresh)
        self.assertEqual([r["kind"] for r in notes], ["overview_roof"])
        (_, layers), = distant
        self.assertEqual(layers.keys(), {"wall_0", "slab_0"})
        original = _faces(body["nodes"], context)
        for name, faces in layers.items():
            np.testing.assert_array_equal(original[name], faces)

    def test_changed_cap_or_extra_neighbour_blocks_replacement(self):
        _, group, old, _ = self.cases["11_12"]
        altered = dict(old, roof_8=old["roof_8"] - [0, 1, 0])
        for owner, mesh in ((group, altered), (dict(group, doors=[{}]), old),
                            (dict(group, fixtures=[{}]), old), (group, dict(old, roof_4=old["roof_8"]))):
            out = rules.replacement("chapel", group["parts"], mesh, group=owner,
                                    field=self.field, fallback=self.fail)
            self.assertIsNone(out)

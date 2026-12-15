"""A house spanning two cells should be repaired once, with the damage left open."""
from types import SimpleNamespace
import unittest

import numpy as np

import jungle_houses as houses
from survey import heights


def profile(x, z):
    return np.where(z < 3.7, 10.95, 9.96) - .69 * np.abs(x)


class Surface:
    def sample(self, east, south, *, raw):
        x, z = south - 251, 101 - east
        void = (x < -1) & (x > -6) & (z > -7) & (z < -1)
        return 13 + np.where(void, .5, profile(x, z))


def fixture():
    anchor = {"name": houses.BASE, "bbox": [-8.14, -9.16, -3, 8.15, 9.16, .5]}
    post = {"name": houses.POST, "bbox": [-.2, -.2, 0, .2, .2, 4.]}
    models = {"base": anchor, "post": post}
    for name in houses.SHEETS:
        models[name] = {"name": name, "bbox": [-1, -.85, -.05, 1, .85, .05]}
    rows = [("anchor", ["base", 0, 1, -1, 0, 101, 251, 13, 0])]
    names = list(houses.SHEETS.elements())
    for i, z in enumerate([-9, -7, -5, -3, -1, 1, 3, 4.5, 7, 9]):
        extent = 10 if i < 7 else 8
        for x in (-extent, -7, -1, 1, 7, extent):
            y = profile(x, z)
            rows.append((str(len(rows)), [names.pop(), 0, .83, -1, 0, 101-z, 251+x, 13+y, 0]))
    for i in range(22):
        rows.append(("p"+str(i), ["post", 0, .9, -.9, 0, 109-1.6*(i//2),
                                   251+(-1)**i*7.6, 13.5, 0]))
    models["beam"] = {"name": houses.BEAM, "bbox": [0, 0, -.38, 12.78, .15, .02]}
    for i in range(116):
        rows.append(("b"+str(i), ["beam", 0, .60, -1, 0, 109-i*.13, 243.4, 17.32, 0]))
    return SimpleNamespace(slug="sanhok", models=models, field=Surface(),
                           jobs={"0_0": dict(instances=rows[:21], families=[["anchor"], ["2", "3"]]),
                                 "0_1": dict(instances=rows[21:], families=[["b1", "60"], ["b16"]])})


def floor():
    return np.array([[[89, 13.5, 241], [113, 13.5, 241], [89, 13.5, 261]],
                     [[113, 13.5, 241], [89, 13.5, 261], [113, 13.5, 261]]], dtype="<f4")


class HouseTests(unittest.TestCase):
    def test_two_tiers_one_owner_and_open_west_side(self):
        snapshot = fixture()
        (key, parts), = houses.collect(snapshot)
        self.assertEqual("0_0", key)
        self.assertEqual(199, len(parts))
        old = {"roof_0": floor()}
        new = houses.restore(parts, old, snapshot.field)
        self.assertEqual({"roof_0", "wall_0"}, set(new))
        points = np.array([[104, 251], [94, 251], [104, 259], [105, 247], [114, 251]])
        hits = heights(new["roof_0"], points)
        np.testing.assert_allclose(hits[:3], [23.95, 22.96, 18.43], atol=.12)
        self.assertTrue(np.isneginf(hits[3:]).all())
        self.assertLess(heights(new["wall_0"], points[:1])[0], 17.65)
        self.assertLessEqual(new["wall_0"][:, :, 1].min(), 13.50)
        for faces in new.values():
            a, b, c = faces.transpose(1, 0, 2)
            self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0))
        np.testing.assert_array_equal(old["roof_0"], floor())
        self.assertIsNone(houses.restore(parts, new, snapshot.field))

    def test_missing_panel_bad_fit_and_other_map(self):
        snapshot = fixture()
        (key, parts), = houses.collect(snapshot)
        parts[1]["origin_height_m"] += 1
        self.assertIsNone(houses.restore(parts, {"slab_0": floor()}, snapshot.field))
        snapshot.jobs["0_1"]["instances"].pop(2)
        self.assertFalse(list(houses.collect(snapshot)))
        snapshot = fixture()
        snapshot.slug = "taego"
        self.assertFalse(list(houses.collect(snapshot)))

    def test_no_support_or_height_confirmation(self):
        s = fixture()
        (_, parts), = houses.collect(s)
        self.assertIsNone(houses.restore(parts, {}, s.field))
        low = SimpleNamespace(sample=lambda x, z, raw: np.full_like(x, 13))
        self.assertIsNone(houses.restore(parts, {"slab_0": floor()}, low))

    def test_retirement_needs_complete_ownership_across_both_cells(self):
        from house_groups import schedule
        s = fixture()
        edits = schedule(s)
        self.assertEqual(set(s.jobs), set(edits))
        self.assertIn("anchor", edits["0_0"].houses)
        self.assertEqual({frozenset(["b1", "60"]), frozenset(["b16"])}, set(edits["0_1"].retired))
        self.assertNotIn(frozenset(["anchor"]), edits["0_0"].retired)
        s.jobs["0_1"]["families"][0].append("unrelated")
        self.assertFalse(schedule(s))

    def test_wall_opening_is_preserved_below_the_existing_ties(self):
        from house_groups import lower_walls
        from forms import Mesh
        s = fixture()
        (_, parts), = houses.collect(s)
        frame = Mesh(parts[0])
        frame.box((-7.8, .5, 2.), (-.9, 10., 2.2))
        frame.box((.9, .5, 2.), (7.8, 10., 2.2))
        frame.box((-2., 8., -1.), (2., 9., 1.))
        walls = frame.faces("wall_0")
        result = lower_walls(parts[0], {"wall_0": walls, "roof_0": walls})
        self.assertEqual({"wall_0"}, set(result))
        ties = result["wall_0"]
        self.assertAlmostEqual(17.3, ties[:, :, 1].max(), delta=.05)
        self.assertGreaterEqual(ties[:, :, 1].min(), 13.47)
        self.assertFalse(np.any((ties[:, :, 2].min(1) < 251) & (ties[:, :, 2].max(1) > 251)))
        self.assertGreater(len(ties), 12)

    def test_unconfirmed_house_cannot_remove_any_neighbour(self):
        from house_groups import schedule
        s = fixture()
        s.field = SimpleNamespace(sample=lambda x, z, raw: np.full_like(x, 13))
        self.assertFalse(schedule(s))

    def test_south_and_east_stair_landings_remain_open(self):
        from house_groups import lower_walls
        from forms import Mesh
        (_, parts), = houses.collect(fixture())
        mesh = Mesh(parts[0])
        mesh.box((-8., .48, 8.5), (8., 5., 9.1))
        mesh.box((7.8, .48, -9), (8., 5., 9.1))
        clipped = lower_walls(parts[0], {"wall_0": mesh.faces("wall_0")})
        points = houses._relative(parts[0], clipped["wall_0"].mean(1))
        self.assertFalse(((points[:, 0] > 4.1) & (points[:, 2] > 3.2)).any())
        self.assertTrue((points[:, 0] < -1).any())

    def test_joint_between_different_roof_heights_is_closed(self):
        s = fixture()
        (_, parts), = houses.collect(s)
        new = houses.restore(parts, {"slab_0": floor()}, s.field)
        panels = houses._relative(parts[0], new["roof_0"])
        joint = panels[np.all(abs(panels[:, :, 2]-3.7) < .12, axis=1)]
        b, c = (joint[:, 1:] - joint[:, :1]).transpose(1, 0, 2)
        self.assertGreater(abs(np.cross(b, c)[:, 2]).sum()/2, 15.)

    def test_existing_roof_masks_only_the_overlapping_area(self):
        s = fixture()
        (_, parts), = houses.collect(s)
        patch = floor() * [1/12, 1, 1/10] + [101-101/12, 10.3, 251-251/10]
        result = houses.restore(parts, {"slab_0": floor(), "roof_1": patch}, s.field)
        self.assertTrue(np.isneginf(heights(result["roof_0"], np.array([[101., 251]]))[0]))

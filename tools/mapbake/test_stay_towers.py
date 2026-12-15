import unittest
from types import SimpleNamespace

import numpy as np

import stay_towers as stays
from forms import Mesh
from survey import heights


class Field:
    def sample(self, x, z, *, raw=False):
        return 69.8 if raw else -8.


def part(name, position):
    x, h, z = position
    return dict(name=name, transform=[1, 0, 0, 1, 500.+x, 450.+z], origin_height_m=16.4+h)


def assembly():
    tower = part(stays.TOWER, (0., 0., 0.))
    tower["local_bounds_m"] = [-2.29, -26.41, -36.81, 2.29, 26.41, 53.44]
    parts = [tower]
    for along in (-1, 1):
        for side in (-1, 1):
            parts.append(part(stays.CABLE, (along*76.8, -1.38, side*13.3)))
            for i in range(10):
                parts.append(part(stays.LOWER, (along*(19.2+6.4*i), -1.38, side*13.29)))
                parts.append(part(stays.UPPER, (along*1.6, 25.87+1.97*i, side*(6.2-.08*i))))
    return parts


def deck(parts):
    mesh = Mesh(parts[0])
    mesh.box((-90., -.63, -13.68), (90., .12, 13.68), role="deck")
    return {"deck_0": mesh.faces("deck_0")}


class StayTowerTests(unittest.TestCase):
    def test_collects_both_cells_and_rejects_already_grouped_anchors(self):
        jobs = {k: {"instances": []} for k in ("1_1", "2_1")}
        models = {name: dict(name=name, bbox=stays.BOUNDS) for name in stays.EXPECTED}
        for i, p in enumerate(assembly()):
            key = "2_1" if p["transform"][4] > 512 else "1_1"
            row = [p["name"], *p["transform"], p["origin_height_m"], 0]
            jobs[key]["instances"].append((str(i), row))
        snapshot = SimpleNamespace(slug="rondo", jobs=jobs, models=models)
        [(key, group)] = stays.collect(snapshot)
        self.assertEqual("1_1", key)
        self.assertEqual(len(group), 85)
        jobs["2_1"]["families"] = [[jobs["2_1"]["instances"][0][0]]]
        self.assertFalse(list(stays.collect(snapshot)))

    def test_rejects_a_gap_and_inverted_socket(self):
        group = assembly()
        mesh = Mesh(group[0])
        for a, b in ((-90., 10.), (14., 90.)):
            mesh.box((a, -.63, -13.68), (b, .12, 13.68), role="deck")
        self.assertIsNone(stays.restore(group, {"deck_0": mesh.faces("deck_0")}, Field()))
        group[3]["origin_height_m"] = 16.4-25.87
        self.assertIsNone(stays.restore(group, deck(group), Field()))

    def test_stays_join_all_anchor_pairs_and_leave_road_clear(self):
        group = assembly()
        result = stays.restore(group, deck(group), Field())
        self.assertEqual({"wall_0"}, set(result))
        faces = result["wall_0"]
        self.assertAlmostEqual(69.84, float(faces[:, :, 1].max()), delta=.02)
        self.assertLess(float(faces[:, :, 1].min()), -8.)
        a, b, c = faces.transpose(1, 0, 2)
        self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0))
        vertices = np.unique(faces.reshape(-1, 3), axis=0)
        self.assertTrue(np.isfinite(vertices).all())
        # Intersect every edge with the lower and upper clearance planes.
        for y in (16.52, 22.):
            start = faces.reshape(-1, 3)
            end = np.roll(faces, 1, axis=1).reshape(-1, 3)
            mask = (start[:, 1] < y) & (end[:, 1] >= y)
            start, end = start[mask], end[mask]
            t = (y-start[:, 1]) / (end[:, 1]-start[:, 1])
            self.assertTrue((abs(start[:, 2]+t*(end[:, 2]-start[:, 2])-450.) > 10).all())
        for p in group:
            if p["name"] != stays.UPPER:
                continue
            center = Mesh(p).origin
            self.assertLess(np.linalg.norm(vertices-center, axis=1).min(), .35)

    def test_absent_road_missing_anchor_and_duplicate_cannot_spawn_towers(self):
        group = assembly()
        layers = deck(group)
        self.assertIsNone(stays.restore(group, {}, Field()))
        self.assertIsNone(stays.restore(group[:-1], layers, Field()))
        self.assertIsNone(stays.restore(group + group[-1:], layers, Field()))
        existing = stays.restore(group, layers, Field())
        self.assertIsNone(stays.restore(group, layers | existing, Field()))
        group[2]["transform"][4] += 4
        self.assertIsNone(stays.restore(group, layers, Field()))

    def test_center_is_open_below_the_road(self):
        group = assembly()
        body = stays.restore(group, deck(group), Field())["wall_0"]
        lower = body[body[:, :, 1].min(1) < 14.]
        value = heights(lower, np.array([[500., 450.]]))[0]
        self.assertFalse(np.isfinite(value))

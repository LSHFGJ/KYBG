import copy
import unittest

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
import thatched_roofs as roofs


def sample():
    parts = []
    for sign in (1, -1):
        for x, height in ((.6, 15.07), (1.58, 14.15), (2.5, 13.18)):
            for z in range(4):
                east = -sign*x
                south = 2.45*z + (2.45 if sign == 1 else 0)
                outline = [[east-sign*.55, south-sign*2.6], [east+sign*.55, south-sign*2.6],
                           [east+sign*.55, south+sign*.22], [east-sign*.55, south+sign*.22]]
                parts.append(dict(name=roofs.MODULE, transform=[sign*.75, 0, 0, sign, east, south],
                                  origin_height_m=height, outlines=[outline]))
    for sign in (1, -1):
        parts.append(dict(name=roofs.HAY, transform=[sign, 0, 0, sign, 0, 0]))
    return parts


class Field:
    def sample(self, x, z, raw=False):
        return np.full(np.asarray(x).shape, 14.5 if raw else 9.)


class Outliers(Field):
    def __init__(self, indices, *, raw=22., ground=9.):
        self.indices = indices
        self.raw = raw
        self.ground = ground

    def sample(self, x, z, raw=False):
        result = super().sample(x, z, raw=raw)
        result[list(self.indices)] = self.raw if raw else self.ground
        return result


class ThatchedRoofsTest(unittest.TestCase):
    def test_single_high_dsm_outlier_and_opposite_sides(self):
        parts = sample()
        self.assertIsNotNone(roofs.build(parts, {}, Outliers([0])))
        self.assertIsNotNone(roofs.build(parts, {}, Outliers([0, 1])))
        self.assertIsNotNone(roofs.build(parts, {}, Outliers([0, 12])))

    def test_rejects_unreliable_surface_or_terrain(self):
        parts = sample()
        for field in (Outliers([0, 1, 2]), Outliers([0, 12, 13]),
                      Outliers([0], raw=10), Outliers([0], ground=18),
                      Outliers([0], raw=float('nan')), Outliers(range(24))):
            with self.subTest(field=field):
                self.assertIsNone(roofs.build(parts, {}, field))

    def test_short_roof_rotated_and_reordered_with_coarse_surface(self):
        parts = sample()
        angle = .73
        rotation = np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]])
        for part in parts:
            tr = np.array(part['transform'], dtype=float)
            if part['name'] == roofs.MODULE:
                origin = tr[4:].copy()
                coords = np.array(part['outlines'][0])
                coords[:, 1] = origin[1] + .77 * (coords[:, 1]-origin[1])
                part['outlines'] = [(coords @ rotation).tolist()]
            tr[:4] = (tr[:4].reshape(2, 2) @ rotation).ravel()
            tr[4:] = tr[4:] @ rotation
            part['transform'] = tr.tolist()

        class CoarseSurface(Field):
            def sample(self, x, z, raw=False):
                return np.full(np.asarray(x).shape, 15.8 if raw else 9.)

        parts = parts[12:] + parts[:12]
        self.assertIsNotNone(roofs.build(parts, {}, CoarseSurface()))

    def test_repairs_only_measured_outlines(self):
        parts = sample()
        result = roofs.build(parts, {}, Field())
        self.assertIsNotNone(result)
        faces = result['roof_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertGreater(len(faces), 24)
        self.assertLessEqual(np.max(faces[:, :, 0]), 3.1)
        self.assertGreaterEqual(np.min(faces[:, :, 0]), -3.1)
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 0))
        self.assertGreater(np.mean(faces[np.abs(faces[:, :, 0]).mean(axis=1) < 1, :, 1]),
                           np.mean(faces[np.abs(faces[:, :, 0]).mean(axis=1) > 2, :, 1]))
        coverage = unary_union([Polygon(p['outlines'][0]) for p in parts if p['name'] == roofs.MODULE])
        self.assertTrue(all(coverage.buffer(.00001).covers(Polygon(tri[:, (0, 2)])) for tri in faces))
        top_area = sum(Polygon(tri[:, (0, 2)]).area for tri in faces[::2])
        self.assertAlmostEqual(coverage.area, top_area, places=4)

    def test_rejects_wrong_map_mixed_and_unreliable_geometry(self):
        parts = sample()
        self.assertFalse(roofs.matches('rondo', parts))
        mixed = copy.deepcopy(parts)
        mixed[0]['name'] = 'SM_DES_Rural_Small_01_Roof_Module_04'
        self.assertFalse(roofs.matches('sanhok', mixed))
        damaged = copy.deepcopy(parts)
        damaged[0]['origin_height_m'] += 3
        self.assertIsNone(roofs.build(damaged, {}, Field()))
        self.assertIsNone(roofs.build(parts, {'wall_0': np.ones((1, 3, 3))}, Field()))

    def test_rejects_surface_mismatch(self):
        class Flat(Field):
            def sample(self, x, z, raw=False):
                return np.zeros(np.asarray(x).shape)
        self.assertIsNone(roofs.build(sample(), {}, Flat()))


if __name__ == '__main__':
    unittest.main()

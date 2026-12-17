import unittest

import numpy as np
from shapely.geometry import Point, box

import ship_platforms as rule
from forms import prism


def fixture():
    hall = box(6108.99, 1536.89, 6135.86, 1587.27)
    hall = hall.difference(box(6110, 1538, 6111, 1572.81))
    def part(name, transform, shape, *, height):
        return {'name': name, 'transform': transform, 'outlines': [list(shape.exterior.coords)],
                'origin_height_m': height}
    parts = [part(rule.HALL, [0, -1, 1, 0, 6122.45, 1562.16], hall, height=2.82),
             part(rule.SHIP21, [-.65, 0, 0, -.65, 6122.45, 1574.22],
                  box(6114, 1568.93, 6130.9, 1579.51), height=2.82),
             part(rule.SHIP31, [-.75, 0, 0, -1, 6122.45, 1547.87],
                  box(6112.505, 1544.17, 6132.395, 1551.57), height=4.47)]
    for transform in rule.SCAFFOLDS:
        parts.append(part(rule.SCAFFOLD, list(transform), box(6120, 1560, 6121, 1561), height=2.81))
    old = {}
    for i, top in enumerate((2.82, 4.57, 6.67, 14.22)):
        faces = prism(hall, bottom=top-.22, top=top)
        old[f'slab_{i}'] = np.tile(faces, (540//len(faces)+1, 1, 1))[:540]
    old['wall_0'] = np.ones((1, 3, 3), dtype=np.float32)
    old['roof_3'] = np.full((1, 3, 3), 3, dtype=np.float32)
    return parts, old


def dual_fixture():
    def part(name, transform, shape, *, height):
        return {'name': name, 'transform': list(transform),
                'outlines': [list(shape.exterior.coords)], 'origin_height_m': height}
    hall1 = box(5910.58, 1536.87, 5937.45, 1587.25)
    hall2 = box(5910.55, 1587.02, 5937.42, 1637.4)
    parts = [part(rule.HALL, [0, 1, -1, 0, 5923.99, 1561.98], hall1, height=2.81),
             part(rule.HALL, [0, 1, -1, 0, 5923.96, 1612.13], hall2, height=2.81),
             part(rule.SHIP21, [.65, 0, 0, .65, 5923.96, 1600.07],
                  box(5915.51, 1594.78, 5932.41, 1605.36), height=2.81),
             part(rule.SHIP31, [.75, 0, 0, 1, 5923.99, 1576.27],
                  box(5914.045, 1572.57, 5933.935, 1579.97), height=4.46),
             part(rule.SHIP31, [.75, 0, 0, 1, 5923.96, 1626.42],
                  box(5914.015, 1622.72, 5933.905, 1630.12), height=4.46)]
    for transform in ((-1, 0, 0, -1, 5913.51, 1559.04),
                      (0, -1, 1, 0, 5927.85, 1571.55),
                      (0, -1, 1, 0, 5925.15, 1593.82),
                      (0, 1, -1, 0, 5920.44, 1607.30),
                      (0, -1, 1, 0, 5927.14, 1607.30),
                      (0, -1, 1, 0, 5927.40, 1631.08),
                      (-1, 0, 0, -1, 5913.48, 1611.99)):
        parts.append(part(rule.SCAFFOLD, transform, box(5911, 1560, 5912, 1561), height=2.8))
    shell = box(5910.55, 1536.87, 5937.45, 1637.40)
    shell = shell.difference(box(5911, 1550, 5912, 1616.667))
    old = {}
    for i, top in enumerate((2.81, 4.56, 6.66, 14.21)):
        faces = prism(shell, bottom=top-.22, top=top)
        old[f'slab_{i}'] = np.tile(faces, (1076//len(faces)+1, 1, 1))[:1076]
    old['wall_0'] = np.ones((1, 3, 3), dtype=np.float32)
    old['roof_3'] = np.ones((1, 3, 3), dtype=np.float32)
    return parts, old


def scaled_dual_fixture():
    def part(name, transform, shape, *, height):
        return {'name': name, 'transform': list(transform),
                'outlines': [list(shape.exterior.coords)], 'origin_height_m': height}
    parts = [part(rule.HALL, [0, -1.02, 1, 0, 6235.34, 1482.90],
                  box(6221.88, 1457.12, 6248.75, 1508.51), height=2.91),
             part(rule.HALL, [0, -1, 1, 0, 6235.34, 1433.18],
                  box(6221.88, 1407.91, 6248.75, 1458.29), height=2.90),
             part(rule.SHIP21, [-.65, 0, 0, -.65, 6235.34, 1445.24],
                  box(6226.89, 1439.95, 6243.79, 1450.53), height=2.90),
             part(rule.SHIP31, [-.765, 0, 0, -1, 6235.34, 1468.32],
                  box(6225.196, 1464.62, 6245.484, 1472.02), height=4.56),
             part(rule.SHIP31, [-.75, 0, 0, -1, 6235.34, 1418.89],
                  box(6225.395, 1415.19, 6245.285, 1422.59), height=4.55)]
    for row in rule.DUAL_CASES[1][0][rule.SCAFFOLD]:
        parts.append(part(rule.SCAFFOLD, row, box(6222, 1430, 6223, 1431), height=2.89))
    shell = box(6221.88, 1407.91, 6248.75, 1508.51)
    cut = shell.area - 2640.78
    shell = shell.difference(box(6223, 1425, 6224, 1425 + cut))
    old = {}
    for i, top in enumerate((2.91, 4.65, 6.76, 14.30)):
        faces = prism(shell, bottom=top-.22, top=top)
        old[f'slab_{i}'] = np.tile(faces, (1012//len(faces)+1, 1, 1))[:1012]
    old['wall_0'] = np.ones((1, 3, 3), dtype=np.float32)
    old['roof_3'] = np.ones((1, 3, 3), dtype=np.float32)
    return parts, old


class ShipPlatformsTest(unittest.TestCase):
    def test_preserves_other_layers_and_hull_platforms(self):
        parts, old = fixture()
        self.assertTrue(rule.matches('taego', parts))
        self.assertFalse(rule.matches('rondo', parts))
        result = rule.build(parts, old, None)
        self.assertIsNotNone(result)
        for key in ('slab_0', 'slab_3', 'wall_0', 'roof_3'):
            self.assertIs(old[key], result[key])
        for key in ('slab_1', 'slab_2'):
            faces = result[key]
            shape = rule._top_shape(faces, faces[:, :, 1].max())
            self.assertTrue(shape.covers(Point(6122, 1548)))
            self.assertTrue(shape.covers(Point(6122, 1574)))
            self.assertFalse(shape.covers(Point(6122, 1562)))
            self.assertAlmostEqual(326.03, shape.area, delta=1)

    def test_rotated_known_family(self):
        parts, old = fixture()
        anchor, rotation = rule.CASES[2]
        matrix = np.asarray(rotation)
        for part in parts:
            part['transform'] = rule._transform(part['transform'], anchor, rotation).tolist()
            part['outlines'] = [((np.asarray(ring) - rule.ORIGIN) @ matrix + anchor).tolist()
                                for ring in part['outlines']]
            part['origin_height_m'] -= .03
        for faces in old.values():
            faces[:, :, (0, 2)] = ((faces[:, :, (0, 2)] - rule.ORIGIN) @ matrix + anchor)
            faces[:, :, 1] -= .03
        result = rule.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(old['slab_3'], result['slab_3'])
        shape = rule._top_shape(result['slab_2'], result['slab_2'][:, :, 1].max())
        self.assertAlmostEqual(326.03, shape.area, delta=1)

    def test_dual_hall_preserves_each_hull_and_other_layers(self):
        parts, old = dual_fixture()
        self.assertTrue(rule.matches('taego', parts))
        result = rule.build(parts, old, None)
        self.assertIsNotNone(result)
        for key in ('slab_0', 'slab_3', 'wall_0', 'roof_3'):
            self.assertIs(old[key], result[key])
        for key in ('slab_1', 'slab_2'):
            shape = rule._top_shape(result[key], result[key][:, :, 1].max())
            for z in (1576, 1600, 1626):
                self.assertTrue(shape.covers(Point(5924, z)))
            self.assertFalse(shape.covers(Point(5924, 1560)))
            self.assertAlmostEqual(473.21, shape.area, delta=1)

    def test_scaled_dual_hall(self):
        parts, old = scaled_dual_fixture()
        result = rule.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(old['slab_3'], result['slab_3'])
        self.assertIs(old['roof_3'], result['roof_3'])
        shape = rule._top_shape(result['slab_1'], result['slab_1'][:, :, 1].max())
        self.assertAlmostEqual(476.15, shape.area, delta=1)
        self.assertTrue(shape.covers(Point(6235, 1468)))
        self.assertFalse(shape.covers(Point(6235, 1500)))

    def test_dual_hall_rejects_unreviewed_or_changed_inputs(self):
        parts, old = dual_fixture()
        parts.append({'name': 'unknown'})
        self.assertFalse(rule.matches('taego', parts))
        parts.pop()
        parts[4]['transform'][4] += 1
        self.assertFalse(rule.matches('taego', parts))
        parts, old = dual_fixture()
        parts[1]['origin_height_m'] += 1
        self.assertIsNone(rule.build(parts, old, None))
        parts, old = dual_fixture()
        old['slab_2'] = old['slab_2'][:-1]
        self.assertIsNone(rule.build(parts, old, None))

    def test_mixed_or_changed_geometry_rejected(self):
        parts, old = fixture()
        parts.append({'name': 'unknown'})
        self.assertFalse(rule.matches('taego', parts))
        parts.pop()
        parts[0]['transform'][4] += 1
        self.assertFalse(rule.matches('taego', parts))
        parts[0]['transform'][4] -= 1
        parts[1]['outlines'] = [[(x + 1, z) for x, z in parts[1]['outlines'][0]]]
        self.assertIsNone(rule.build(parts, old, None))
        parts, old = fixture()
        old['slab_1'] = old['slab_1'][:3]
        self.assertIsNone(rule.build(parts, old, None))


if __name__ == '__main__':
    unittest.main()

import unittest

import numpy as np
from shapely.geometry import Point, box

import ship_parts
from forms import prism


def fixture():
    def part(name, transform, outline, *, heights):
        return {'name': name, 'transform': transform,
                'outlines': [list(outline.exterior.coords)],
                'vertical_bounds_m': heights, 'origin_height_m': heights[0]}
    hall = box(6109.04, 1587.27, 6135.91, 1637.65)
    hall = hall.difference(box(6110, 1588, 6111, 1622.81))
    parts = [
        part(ship_parts.SHIP, [.75, 0, 0, 1, 6122.45, 1626.67],
             box(6112.505, 1622.97, 6132.395, 1630.37), heights=[4.47, 10.34]),
        part(ship_parts.HALL, [0, 1, -1, 0, 6122.45, 1612.38],
             hall, heights=[-3.06, 17.75]),
        part(ship_parts.SCAFFOLD, [-1, 0, 0, -1, 6111.97, 1609.44],
             box(6111.1, 1608.24, 6112.84, 1610.64), heights=[2.81, 5.78]),
        part(ship_parts.SCAFFOLD, [0, -1, 1, 0, 6126.31, 1621.95],
             box(6125.11, 1621.08, 6127.51, 1622.82), heights=[2.81, 5.78]),
    ]
    old = {}
    for i, top in enumerate((2.82, 4.52, 6.67)):
        faces = prism(hall, bottom=top-.22, top=top)
        old[f'slab_{i}'] = np.tile(faces, (540//len(faces)+1, 1, 1))[:540]
    old['wall_0'] = np.array([[[6110, 3, 1600], [6110, 4, 1600],
                                [6111, 4, 1600]]], dtype='<f4')
    return parts, old


def second_fixture():
    parts, old = fixture()
    transforms = [[0, .75, -1, 0, 5834.32, 1447.72],
                  [-1, 0, 0, -1, 5848.61, 1447.72],
                  [0, -1, 1, 0, 5851.55, 1437.24],
                  [1, 0, 0, 1, 5839.04, 1451.58]]
    for part, transform in zip(parts, transforms):
        part['transform'] = transform
        part['outlines'] = [[(5848.61-(z-1612.38), 1447.72+(x-6122.45))
                             for x, z in ring] for ring in part['outlines']]
        part['vertical_bounds_m'] = [v-.03 for v in part['vertical_bounds_m']]
        part['origin_height_m'] -= .03
    for faces in old.values():
        x, z = faces[:, :, 0].copy(), faces[:, :, 2].copy()
        faces[:, :, 0] = 5848.61-(z-1612.38)
        faces[:, :, 2] = 1447.72+(x-6122.45)
        faces[:, :, 1] -= .03
    return parts, old


class ShipPartsTest(unittest.TestCase):
    def test_trim_only_false_upper_slabs(self):
        parts, old = fixture()
        self.assertTrue(ship_parts.matches('taego', parts))
        result = ship_parts.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(old['slab_0'], result['slab_0'])
        self.assertIs(old['wall_0'], result['wall_0'])
        for key in ('slab_1', 'slab_2'):
            top = result[key][:, :, 1].max()
            shape = ship_parts._top_shape(result[key], top)
            self.assertTrue(shape.covers(Point(6122, 1626)))
            self.assertFalse(shape.covers(Point(6122, 1600)))
            self.assertAlmostEqual(147.19, shape.area, delta=.2)
            faces = result[key]
            area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                           faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue(np.all(area > 0))

    def test_rotated_hall_preserves_ground_and_crops_ship_levels(self):
        parts, old = second_fixture()
        self.assertTrue(ship_parts.matches('taego', parts))
        result = ship_parts.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(old['slab_0'], result['slab_0'])
        self.assertIs(old['wall_0'], result['wall_0'])
        for key in ('slab_1', 'slab_2'):
            faces = result[key]
            shape = ship_parts._top_shape(faces, faces[:, :, 1].max())
            self.assertAlmostEqual(147.19, shape.area, delta=.2)
            self.assertTrue(shape.covers(Point(5834.32, 1447.72)))
            self.assertFalse(shape.covers(Point(5860, 1447.72)))

    def test_reject_unknown_placements_and_changed_slabs(self):
        parts, old = fixture()
        self.assertFalse(ship_parts.matches('rondo', parts))
        parts[0]['transform'][4] += 1
        self.assertFalse(ship_parts.matches('taego', parts))
        parts[0]['transform'][4] -= 1
        parts.append({'name': 'unreviewed', 'transform': [1, 0, 0, 1, 0, 0]})
        self.assertFalse(ship_parts.matches('taego', parts))
        parts.pop()
        old['slab_1'] = old['slab_1'][:3]
        self.assertIsNone(ship_parts.build(parts, old, None))


if __name__ == '__main__':
    unittest.main()

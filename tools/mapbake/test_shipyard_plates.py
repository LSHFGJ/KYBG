import unittest

import numpy as np
from shapely.geometry import Point, box
from shapely.ops import unary_union

import shipyard_plates as plates
from forms import prism


def fixture(index):
    anchor = plates.ANCHORS[index]
    names = plates.COMMON | plates.EXTRAS[index]
    parts = [{'name': name, 'transform': [-1, 0, 0, -1, anchor, 1587.85]}
             for name, count in names.items() for _ in range(count)]
    body = plates._one(parts, plates.BODY)
    body['vertical_bounds_m'] = [-1.24, 30.27]
    plates._one(parts, plates.INSIDE)['transform'][4:] = [anchor+.02, 1587.9]
    for name, x, edge in ((plates.SIDES[0], anchor+28.39, anchor+24.90),
                          (plates.SIDES[1], anchor-28.36, anchor-24.87)):
        part = plates._one(parts, name)
        part['transform'][4:] = [x, 1574.35]
        part['outlines'] = [list(box(min(x, edge), 1559.85,
                                     max(x, edge), 1634.32).exterior.coords)]
    shape = box(anchor-33.56, 1539.93, anchor+33.56, 1636.17)
    holes = []
    for i, (x, z) in enumerate(plates.STAIR_CENTERS):
        width, length = (7.56, 2.55) if i in (2, 7) else (2.55, 7.56)
        x, z = x+anchor, z+1587.85
        holes.append(box(x-width/2, z-length/2, x+width/2, z+length/2))
    perforated = shape.difference(unary_union(holes))
    old = {}
    for i, top in enumerate((*plates.TOPS, 27.46)):
        punched = top == (7.88 if index == 0 else 5.53)
        faces = prism(perforated if punched else shape, bottom=top-.22, top=top)
        count = 340 if punched else 140
        old[f'slab_{i}'] = np.tile(faces, ((count+len(faces)-1)//len(faces), 1, 1))[:count]
    old['wall_0'] = np.array([[[anchor, 3, 1588], [anchor, 4, 1588],
                                [anchor+1, 4, 1588]]], dtype='<f4')
    return parts, old


class ShipyardPlatesTest(unittest.TestCase):
    def test_trim_both_halls_and_preserve_platforms_and_walls(self):
        for index in range(2):
            with self.subTest(index=index):
                parts, old = fixture(index)
                result = plates.build(parts, old, None)
                self.assertIsNotNone(result)
                self.assertIs(old['wall_0'], result['wall_0'])
                self.assertIs(old['slab_8'], result['slab_8'])
                anchor = plates.ANCHORS[index]
                guard = plates._stair_guard(old, anchor)
                self.assertTrue(guard.covers(Point(anchor+23.2, 1582)))
                for i, top in enumerate(plates.TOPS):
                    faces = result[f'slab_{i}']
                    shape = plates._top_shape(faces, top)
                    self.assertFalse(shape.covers(Point(anchor, 1588)))
                    self.assertFalse(shape.covers(Point(anchor, 1635)))
                    self.assertTrue(shape.covers(Point(anchor-30, 1588)))
                    self.assertTrue(shape.covers(Point(anchor+30, 1588)))
                    before = plates._top_shape(old[f'slab_{i}'], top)
                    self.assertLess(before.intersection(guard).difference(shape).area, .2)
                    areas = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                     faces[:, 2]-faces[:, 0]), axis=1)
                    self.assertTrue(np.all(areas > 0))

    def test_reject_unreviewed_groups_and_changed_geometry(self):
        parts, old = fixture(0)
        self.assertFalse(plates.matches('rondo', parts))
        parts.append({'name': 'SM_Tiger_Hospital_Basement_metalfloor',
                      'transform': [-1, 0, 0, -1, 0, 0]})
        self.assertFalse(plates.matches('taego', parts))
        self.assertIsNone(plates.build(parts, old, None))
        parts.pop()
        old['slab_0'] = old['slab_0'][:3]
        result = plates.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(old['slab_0'], result['slab_0'])
        self.assertIsNot(old['slab_1'], result['slab_1'])


if __name__ == '__main__':
    unittest.main()

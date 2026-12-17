import unittest

import numpy as np
from shapely.geometry import box, Polygon
from shapely.ops import unary_union

import sales_plates
from forms import prism


def part(name, shape, origin, *, cuts):
    return {'name': name, 'transform': [1, 0, 0, 1, 0, 0],
            'origin_height_m': origin, 'key': name, 'model': {},
            'outlines': [list(shape.exterior.coords)],
            'sections': [{'height_m': h} for h in cuts]}


def fixture():
    body = box(0, 0, 30, 22.2)
    floor = [box(-1, 1, 3, 5), box(27, 17, 31, 21)]
    machine = [box(x, 10, x + 1.75, 12) for x in (5, 10, 15)]
    parts = [part(sales_plates.BODY, body, 10, cuts=[11])]
    parts += [part(sales_plates.STORE, box(x, 3, x + 4, 8), 10.5, cuts=[10.5])
              for x in (5, 10, 15)]
    parts += [part(sales_plates.MACHINE, p, 15.92, cuts=[8.27, 12.57]) for p in machine]
    parts += [part(sales_plates.FLOOR, p, 8.12, cuts=[5.72]) for p in floor]
    old = {'slab_-1': prism(unary_union([body, *floor]), bottom=5.5, top=5.72),
           'slab_0': prism(body, bottom=8.05, top=8.27),
           'slab_1': prism(body, bottom=10.8, top=11.02),
           'wall_0': prism(box(0, 0, .2, 22.2), bottom=10, top=14),
           'roof_0': prism(body, bottom=16, top=16.2)}
    return parts, old, floor, machine


def top_shape(faces):
    high = faces[:, :, 1].max()
    return unary_union([Polygon(t[:, (0, 2)]) for t in faces
                        if np.all(abs(t[:, 1] - high) < .001)])


class SalesPlatesTest(unittest.TestCase):
    def test_clips_only_foreign_levels_and_retains_contributors(self):
        parts, old, floor, machine = fixture()
        self.assertTrue(sales_plates.matches('rondo', parts))
        fresh = sales_plates.build(parts, old, None)
        self.assertIsNotNone(fresh)
        for name in ('slab_1', 'wall_0', 'roof_0'):
            np.testing.assert_array_equal(old[name], fresh[name])
        for key, shapes in [('slab_-1', floor), ('slab_0', machine)]:
            self.assertLess(top_shape(fresh[key]).symmetric_difference(unary_union(shapes)).area, .02)
            self.assertEqual(np.dtype('float32'), fresh[key].dtype)
            a, b, c = fresh[key].transpose(1, 0, 2)
            self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0))

    def test_rejects_mixed_or_unverified_geometry(self):
        parts, old, _, _ = fixture()
        self.assertFalse(sales_plates.matches('erangel', parts))
        self.assertFalse(sales_plates.matches('rondo', parts + [parts[0]]))
        mixed = parts + [part('SM_RO_UnderGround_01', box(0, 0, 2, 2), 10, cuts=[9])]
        self.assertFalse(sales_plates.matches('rondo', mixed))
        altered = dict(old, slab_0=prism(box(0, 0, 5, 5), bottom=8.05, top=8.27))
        self.assertIsNone(sales_plates.build(parts, altered, None))
        parts[0]['sections'].append({'height_m': 8.27})
        self.assertIsNone(sales_plates.build(parts, old, None))

    def test_screen_accepts_only_initial_fields_and_checks_transform(self):
        parts, _, _, _ = fixture()
        initial = [{k: p[k] for k in ('name', 'transform', 'origin_height_m', 'key', 'model')}
                   for p in parts]
        self.assertTrue(sales_plates.matches('rondo', initial))
        initial[0]['transform'] = [1, 0, 0, 0, 0, 0]
        self.assertFalse(sales_plates.matches('rondo', initial))

    def test_preserves_non_target_levels_and_refuses_unknown_levels(self):
        parts, old, _, _ = fixture()
        old['stair_0'] = prism(box(8, 8, 9, 9), bottom=9, top=13)
        fresh = sales_plates.build(parts, old, None)
        np.testing.assert_array_equal(old['stair_0'], fresh['stair_0'])
        old['slab_2'] = prism(box(5, 5, 8, 8), bottom=12, top=12.22)
        self.assertIsNone(sales_plates.build(parts, old, None))

    def test_refuses_unverified_contributor_position_or_section(self):
        parts, old, _, _ = fixture()
        parts[-1]['outlines'] = [list(box(100, 100, 104, 104).exterior.coords)]
        self.assertIsNone(sales_plates.build(parts, old, None))
        parts, old, _, _ = fixture()
        parts[4]['sections'][0]['height_m'] += .2
        self.assertIsNone(sales_plates.build(parts, old, None))


if __name__ == '__main__':
    unittest.main()

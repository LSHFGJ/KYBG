import unittest

import numpy as np
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

from forms import prism
import tenement_plates as plates


ROWS = [
    ('Heaven_SteelPlates01', [-.004, .513, -.513, -.004, 1.92, 13.91]),
    ('Heaven_SteelPlates01', [-.003, -.513, .513, -.003, -2.5, 5.58]),
    ('Heaven_SteelPlates01', [-.003, -.511, .513, -.003, -2.5, 6.22]),
    ('Heaven_SteelPlates01', [-.003, -.505, .462, -.003, -2.5, 6.81]),
    ('Heaven_SteelStack03', [.452, 0, 0, .505, 2.39, -6]),
    ('Heaven_SteelStack03', [.324, 0, 0, .505, 7.84, -.11]),
    ('Heaven_SteelStack03', [-.454, 0, 0, -.53, 2.42, -6.01]),
    ('Heaven_SteelStack03', [.324, 0, 0, .505, .83, 5.34]),
    ('Heaven_SteelStack03', [-.002, .324, -.505, -.003, 1.86, 12.65]),
    ('Heaven_SteelStackB03', [.511, 0, 0, .59, 7.77, -.1]),
    ('Heaven_SteelStackB03', [.59, 0, 0, .59, .62, 5.35]),
    ('Heaven_SteelStackB03', [.003, .59, -.59, .003, -2.85, 4.09]),
    ('Heaven_SteelStackB03', [.003, .59, -.59, .003, -2.85, 4.09]),
]


def fixture():
    x, z = 630.84, 533.53
    outline = box(x-9.5, z-15.15, x+9.5, z+15.15)
    body = {'name': 'Heaven_Small_01', 'transform': [1, 0, 0, 1, x, z],
            'origin_height_m': 11.32, 'outlines': [list(outline.exterior.coords)],
            'sections': [{'height_m': 11.82}]}
    parts = [body]
    for name, transform in ROWS:
        t = list(transform)
        t[4] += x
        t[5] += z
        parts.append({'name': name, 'transform': t, 'origin_height_m': 11.83,
                      'sections': [{'height_m': 13.53}], 'outlines': []})
    stack = parts[-1]
    stack['origin_height_m'] = 14.02
    stack['sections'] = [{'height_m': 15.72}]
    footprint = box(625.69, 536.49, 629.98, 538.75)
    stack['outlines'] = [list(footprint.exterior.coords)]
    old = {'slab_0': prism(outline, bottom=11.65, top=11.87),
           'slab_1': prism(outline, bottom=15.50, top=15.72),
           'wall_0': np.array([[[620, 10, 530], [620, 11, 530],
                                 [620, 11, 531]]], dtype='<f4')}
    return parts, old, footprint


def top_shape(faces, height):
    tris = faces[np.all(np.abs(faces[:, :, 1]-height) < .002, axis=1)]
    return unary_union([Polygon(tri[:, (0, 2)]) for tri in tris])


class TenementPlatesTest(unittest.TestCase):
    def test_corner_supports_do_not_fill_lower_openings(self):
        parts, old, _ = fixture()
        x, z = parts[0]['transform'][4:]
        top = 15.72
        corners = [(x+dx, z+dz) for dx in (-9.05, 9.05) for dz in (-14.75, 14.75)]
        old['wall_0'] = np.array([[[a, top, b], [a+.01, top, b],
                                   [a, top-1, b]] for a, b in corners], dtype='<f4')
        old['wall_1'] = np.empty((0, 3, 3), dtype='<f4')
        old['roof_1'] = prism(box(x-9.5, z-15.15, x+9.5, z+15.15),
                              bottom=19.61, top=19.93)
        result = plates.build(parts, old, None)
        self.assertEqual(48, len(result['wall_1']))
        self.assertGreaterEqual(float(result['wall_1'][:, :, 1].min()), top-.001)
        self.assertAlmostEqual(19.61, float(result['wall_1'][:, :, 1].max()), places=2)
        self.assertIs(old['wall_0'], result['wall_0'])
        old['wall_0'] = old['wall_0'][:-1]
        self.assertEqual(0, len(plates.build(parts, old, None)['wall_1']))

    def test_rotated_instance_with_different_height(self):
        parts, old, footprint = fixture()
        source = np.array([630.84, 533.53])
        target = np.array([478.79, 734.57])
        rotation = np.array([[0, 1], [-1, 0]])
        for part in parts:
            t = part['transform']
            basis = np.array(t[:4]).reshape(2, 2) @ rotation
            position = (np.array(t[4:])-source) @ rotation + target
            part['transform'] = [*basis.ravel(), *position]
            part['outlines'] = [((np.array(r)-source) @ rotation + target).tolist()
                                for r in part['outlines']]
            part['origin_height_m'] -= 6.79
            for section in part['sections']:
                section['height_m'] -= 6.79
        for key, faces in old.items():
            old[key] = faces.copy()
            old[key][:, :, (0, 2)] = (faces[:, :, (0, 2)]-source) @ rotation + target
            old[key][:, :, 1] -= 6.79
        self.assertTrue(plates.matches('haven', parts))
        result = plates.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(old['slab_0'], result['slab_0'])
        expected = Polygon((np.array(footprint.exterior.coords)-source) @ rotation + target)
        self.assertLess(top_shape(result['slab_1'], 8.93).symmetric_difference(expected).area, .02)

    def test_mixed_group_trims_only_high_plate(self):
        parts, old, footprint = fixture()
        shift = np.array([.25, 0, 74.97], dtype=float)
        for part in parts:
            part['transform'][4] += shift[0]
            part['transform'][5] += shift[2]
            part['outlines'] = [(np.array(ring) + shift[[0, 2]]).tolist()
                                for ring in part['outlines']]
        parts[-1]['origin_height_m'] += .01
        parts[-1]['sections'][0]['height_m'] += .01
        parts.append({'name': 'Heaven_SteelStack01', 'transform': [1, 0, 0, 1, 620.83, 602.54],
                      'origin_height_m': 11.45, 'sections': [{'height_m': 11.45}],
                      'outlines': []})
        old = {key: faces + shift.astype('<f4') for key, faces in old.items()}
        old['slab_1'][:, :, 1] += .01
        lower = np.concatenate((old['slab_0'], old['wall_0']))
        old['slab_0'] = lower
        self.assertTrue(plates.matches('haven', parts))
        result = plates.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(lower, result['slab_0'])
        self.assertIs(old['wall_0'], result['wall_0'])
        expected = Polygon(np.array(footprint.exterior.coords) + shift[[0, 2]])
        self.assertLess(top_shape(result['slab_1'], 15.73).symmetric_difference(expected).area, .02)
        parts[-1]['sections'][0]['height_m'] = 15.73
        self.assertIsNone(plates.build(parts, old, None))

    def test_reduce_false_full_plate_to_steel_footprint(self):
        parts, old, footprint = fixture()
        self.assertTrue(plates.matches('haven', parts))
        self.assertGreater(top_shape(old['slab_1'], 15.72).area, 570)
        result = plates.build(parts, old, None)
        self.assertIsNotNone(result)
        shape = top_shape(result['slab_1'], 15.72)
        self.assertLess(shape.symmetric_difference(footprint).area, .02)
        self.assertFalse(shape.covers(Point(635, 530)))
        self.assertIs(old['slab_0'], result['slab_0'])
        self.assertIs(old['wall_0'], result['wall_0'])
        faces = result['slab_1']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                       faces[:, 2]-faces[:, 0]), axis=1) > 0))

    def test_exclude_mixed_and_fire_escape_groups(self):
        parts, old, _ = fixture()
        self.assertFalse(plates.matches('rondo', parts))
        parts.append({'name': 'Heaven_SteelStack01', 'transform': [1, 0, 0, 1, 620, 527]})
        self.assertFalse(plates.matches('haven', parts))
        self.assertIsNone(plates.build(parts, old, None))
        corner = [{'name': name, 'transform': [1, 0, 0, 1, 0, 0]} for name in
                  ['Heaven_BeautifulCorner_01', 'SM_Heaven_ElevatedSteps_01',
                   'SM_Heaven_ElevatedSteps_01', 'SM_Heaven_FireEscape_01',
                   'SM_Heaven_FireEscape_01', 'SM_Heaven_FireEscape_01']]
        self.assertFalse(plates.matches('haven', corner))
        self.assertIsNone(plates.build(corner, old, None))

    def test_reject_changed_slab_or_stack_section(self):
        parts, old, _ = fixture()
        old['slab_1'] = prism(box(630, 530, 631, 531), bottom=15.50, top=15.72)
        self.assertIsNone(plates.build(parts, old, None))
        parts, old, _ = fixture()
        parts[-1]['sections'][0]['height_m'] += 1
        self.assertIsNone(plates.build(parts, old, None))
        parts, old, _ = fixture()
        parts[0]['sections'].append({'height_m': 15.72})
        self.assertIsNone(plates.build(parts, old, None))
        parts, old, _ = fixture()
        parts[-1]['transform'][4] += 1
        self.assertFalse(plates.matches('haven', parts))

    def test_unreviewed_location_does_not_match(self):
        parts, _, _ = fixture()
        for part in parts:
            part['transform'][4] += 20
        self.assertFalse(plates.matches('haven', parts))


if __name__ == '__main__':
    unittest.main()

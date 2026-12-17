import unittest
import copy

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from forms import prism
import coil_plates as plates


def fixture():
    parts = []
    body = {'name': plates.BODY, 'transform': [1, 0, 0, 1, 0, 0],
            'origin_height_m': 10, 'local_bounds_m': plates.BODY_BOUNDS,
            'sections': [{'height_m': 10.5}, {'height_m': 14.5}],
            'outlines': [list(box(-14.12, -26.77, 14.12, 26.77).exterior.coords)]}
    parts.append(body)
    for name, entries in plates.LAYOUT.items():
        for matrix, xy, height in entries:
            x, z = xy
            low, high = plates.PROP_VERTICAL[name]
            parts.append({'name': name, 'transform': [*matrix, x, z],
                          'origin_height_m': 10 + height,
                          'local_bounds_m': plates.PROP_BOUNDS[name],
                          'vertical_bounds_m': [10 + height + low, 10 + height + high],
                          'sections': [],
                          'outlines': [list(box(x-.4, z-.4, x+.4, z+.4).exterior.coords)]})
    plan = box(-14.12, -26.77, 14.12, 26.77)
    old = {f'slab_{i}': np.tile(prism(plan, bottom=10+h-.22, top=10+h), (12, 1, 1))[:140]
           for i, h in enumerate((.82, 2.2, 4.5, 6.21, 8.14))}
    old['wall_0'] = old['slab_0'].copy()
    return parts, old


def top_shape(faces):
    top = faces[:, :, 1].max()
    return unary_union([Polygon(t[:, [0, 2]]) for t in faces
                        if np.all(abs(t[:, 1] - top) < .002) and Polygon(t[:, [0, 2]]).area])


class CoilPlatesTest(unittest.TestCase):
    def test_clip_cargo_and_preserve_floors(self):
        parts, old = fixture()
        self.assertTrue(plates.matches('deston', parts))
        self.assertFalse(plates.matches('taego', parts))
        result = plates.build(parts, old, None)
        self.assertIsNotNone(result)
        for key in ('slab_0', 'slab_2', 'wall_0'):
            self.assertIs(old[key], result[key])
        for key in ('slab_1', 'slab_3', 'slab_4'):
            self.assertLess(top_shape(result[key]).area, 40)
            self.assertGreater(top_shape(result[key]).area, .5)
            self.assertAlmostEqual(float(old[key][:, :, 1].max()),
                                   float(result[key][:, :, 1].max()), places=3)
            height = float(old[key][:, :, 1].max())
            expected = unary_union([Polygon(p['outlines'][0]) for p in parts[1:]
                                    if p['vertical_bounds_m'][0] - .04 <= height
                                    <= p['vertical_bounds_m'][1] + .04])
            expected = expected.intersection(Polygon(parts[0]['outlines'][0]))
            self.assertLess(top_shape(result[key]).symmetric_difference(expected).area, .01)

    def test_reject_mixed_moved_and_body_section(self):
        parts, old = fixture()
        parts.append(dict(parts[-1]))
        self.assertFalse(plates.matches('deston', parts))
        self.assertIsNone(plates.build(parts, old, None))
        parts.pop()
        parts[1]['transform'][4] += 1
        self.assertFalse(plates.matches('deston', parts))
        parts[1]['transform'][4] -= 1
        parts[0]['sections'].append({'height_m': 12.2})
        self.assertIsNone(plates.build(parts, old, None))

    def test_ambiguous_and_invalid_geometry(self):
        parts, old = fixture()
        old['slab_9'] = old['slab_1'].copy()
        self.assertIsNone(plates.build(parts, old, None))
        del old['slab_9']
        old['slab_1'][0, 0, 0] = np.nan
        self.assertIsNone(plates.build(parts, old, None))
        parts, old = fixture()
        old['slab_1'][0, 0, 1] = np.nan
        self.assertIsNone(plates.build(parts, old, None))

    def test_joined_pair_keeps_both_yards_and_floors(self):
        parts, old = fixture()
        second = copy.deepcopy(parts)
        for part in second:
            part['transform'][5] += 53.45
            part['outlines'] = [[[x, z+53.45] for x, z in ring]
                                for ring in part['outlines']]
        parts += second
        plan = unary_union([box(-14.12, -26.77, 14.12, 26.77),
                            box(-14.12, 26.68, 14.12, 80.22)])
        for i, h in enumerate((.82, 2.2, 4.5, 6.21, 8.14)):
            faces = prism(plan, bottom=10+h-.22, top=10+h)
            old[f'slab_{i}'] = np.tile(faces, (24, 1, 1))[:268]
        result = plates.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(old['slab_2'], result['slab_2'])
        shape = top_shape(result['slab_1'])
        self.assertGreater(shape.intersection(box(-20, -30, 20, 30)).area, 1)
        self.assertGreater(shape.intersection(box(-20, 30, 20, 85)).area, 1)


if __name__ == '__main__':
    unittest.main()

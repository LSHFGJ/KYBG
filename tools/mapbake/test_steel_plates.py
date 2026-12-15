import unittest

import numpy as np
from shapely.geometry import box
from forms import prism
import steel_plates as plates


def fixture(x=0, z=0, height=1.19):
    parts = [{'name': plates.BODY, 'transform': [1, 0, 0, 1, x, z]}]
    for name, positions in plates.LAYOUT.items():
        parts.extend({'name': name, 'transform': [1, 0, 0, 1, x+px, z+pz]}
                     for px, pz in positions)
    body = next(p for p in parts if p['name'] == plates.BODY)
    body.update(origin_height_m=height, local_bounds_m=[-26, -12.45, -3.5, 28.21, 11.51, 10.75],
                sections=[{'height_m': height + v} for v in (.5, 4.5, 8)],
                outlines=[list(box(x-27, z-10, x+27.18, z+10).exterior.coords)])
    stacks = [p for p in parts if p['name'] == plates.STACK]
    for p in stacks:
        p.update(local_bounds_m=[-1.91, -3.9, 0, 1.91, 3.9, 5.67],
                 sections=[{'height_m': height+2.2}], outlines=[])
    stacks[0]['sections'] = [{'height_m': height+6.19}]
    stacks[0]['outlines'] = [list(box(x, z, x+2, z+2.63).exterior.coords)]
    top = height+6.19
    slab = prism(box(x-27, z-10, x+27.18, z+10), bottom=top-.22, top=top)
    old = {'slab_1': slab.copy(), 'slab_2': np.tile(slab, (7, 1, 1)),
           'slab_3': slab.copy(), 'wall_1': slab.copy()}
    return parts, old


class SteelPlatesTest(unittest.TestCase):
    def test_translated_group(self):
        parts, old = fixture(3000, 2000, 30)
        self.assertTrue(plates.matches('deston', parts))
        result = plates.build(parts, old, None)
        self.assertNotIn('slab_2', result)
        for key in ('slab_1', 'slab_3', 'wall_1'):
            self.assertIs(old[key], result[key])

    def test_candidate_with_keyword_stack(self):
        parts, old = fixture(3000, 2000, 30)
        height, body, stack = plates._source(parts)
        self.assertEqual(['slab_2'], list(plates._candidate(old, height, body, stack=stack)))
        with self.assertRaises(TypeError):
            list(plates._candidate(old, height, body, stack))

    def test_preserve_mixed_and_same_height_body(self):
        parts, old = fixture()
        self.assertFalse(plates.matches('rondo', parts))
        parts.append({'name': 'Heaven_SteelStack02', 'transform': [1, 0, 0, 1, 0, 0]})
        self.assertFalse(plates.matches('deston', parts))
        self.assertIsNone(plates.build(parts, old, None))
        parts.pop()
        parts[1]['transform'][4] += 1
        self.assertFalse(plates.matches('deston', parts))
        parts[1]['transform'][4] -= 1
        body = next(p for p in parts if p['name'] == plates.BODY)
        body['sections'].append({'height_m': 1.19+6.19})
        self.assertIsNone(plates.build(parts, old, None))

    def test_rotated_layout_and_ambiguous_slabs(self):
        parts, old = fixture(3000, 2000, 30)
        for part in parts:
            t = part['transform']
            dx, dz = t[4]-3000, t[5]-2000
            part['transform'] = [0, 1, -1, 0, 3000-dz, 2000+dx]
        self.assertTrue(plates.matches('deston', parts))
        parts, old = fixture()
        old['slab_4'] = old['slab_2'].copy()
        self.assertIsNone(plates.build(parts, old, None))

    def test_reject_changed_geometry_and_stack(self):
        parts, old = fixture()
        old['slab_2'] = old['slab_2'][:3]
        self.assertIsNone(plates.build(parts, old, None))
        parts, old = fixture()
        next(p for p in parts if p['name'] == plates.STACK)['sections'] = []
        self.assertIsNone(plates.build(parts, old, None))


if __name__ == '__main__':
    unittest.main()

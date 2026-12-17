import json
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
import winter_glass


ROOT = Path('target/atlas-input/vikendi')


def source_groups():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = {}
    with (ROOT / 'models.pack').open('rb') as stream:
        for offset, length in data['models']['blocks'].values():
            stream.seek(offset)
            models.update(json.loads(stream.read(length)))
    job = next(j for j in data['jobs'] if j['id'] == '7_13')
    with (ROOT / 'jobs.pack').open('rb') as stream:
        stream.seek(job['span'][0])
        raw = json.loads(stream.read(job['span'][1]))
    rows = dict(raw['instances'])
    groups = [f for f in raw['families'] if '7_13/b/312' in f or '7_13/b/298' in f]
    return [[instance_record(rows[k], models[rows[k][0]], key=k) for k in f] for f in groups]


@unittest.skipUnless((ROOT / 'prepass.json').exists(), 'offline data missing')
class WinterGlassTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups = source_groups()

    def test_only_two_reviewed_groups_match(self):
        self.assertEqual(2, len(self.groups))
        for group in self.groups:
            minimal = [{k: p[k] for k in ('name', 'transform')} for p in group]
            self.assertTrue(winter_glass.matches('vikendi', minimal))
            perturbed = [{'name': p['name'],
                          'transform': [v + .00001 for v in p['transform']]} for p in minimal]
            self.assertTrue(winter_glass.matches('vikendi', list(reversed(perturbed))))
            self.assertFalse(winter_glass.matches('erangel', minimal))
            self.assertFalse(winter_glass.matches('vikendi', minimal[:-1]))
            changed = [dict(p) for p in minimal]
            changed[0]['name'] = 'unreviewed'
            self.assertFalse(winter_glass.matches('vikendi', changed))
            changed = [dict(p) for p in minimal]
            changed[0]['transform'] = list(changed[0]['transform'])
            changed[0]['transform'][4] += .1
            self.assertFalse(winter_glass.matches('vikendi', changed))
            changed = [dict(p) for p in minimal]
            part = next(p for p in changed if p['name'] == winter_glass.ROOF)
            part['transform'] = list(part['transform'])
            part['transform'][0] += .1
            self.assertFalse(winter_glass.matches('vikendi', changed))

    def test_authored_hole_and_existing_roof_are_kept_open(self):
        part = next(p for p in self.groups[0] if p['name'] == winter_glass.ROOF)
        faces = winter_glass._add(part, {})
        projection = unary_union([Polygon(t[:, [0, 2]]) for t in faces])
        a, b, c, d, east, south = part['transform']
        hole = Point(a * -8 + c * 1.4 + east, b * -8 + d * 1.4 + south)
        self.assertFalse(projection.covers(hole))
        self.assertAlmostEqual(8.64, projection.area, delta=.03)
        cover = np.array([[[1700, 70, 3300], [2100, 70, 3300], [2100, 70, 3600]],
                          [[1700, 70, 3300], [2100, 70, 3600], [1700, 70, 3600]]], dtype='<f4')
        self.assertEqual(0, len(winter_glass._add(part, {'roof_3': cover})))

    def test_adds_only_authored_b_facets_and_preserves_old(self):
        marker = np.array([[[1, 2, 3], [2, 2, 3], [1, 2, 4]]], dtype='<f4')
        for group in self.groups:
            old = {'wall_0': marker.copy(), 'roof_0': marker.copy()}
            out = winter_glass.build(group, old, None)
            np.testing.assert_array_equal(marker, out['wall_0'])
            np.testing.assert_array_equal(marker, out['roof_0'][:1])
            added = out['roof_0'][1:]
            self.assertGreater(len(added), 0)
            self.assertEqual(np.dtype('<f4'), added.dtype)
            self.assertTrue(np.isfinite(added).all())
            self.assertTrue((np.linalg.norm(np.cross(added[:, 1]-added[:, 0],
                                                    added[:, 2]-added[:, 0]), axis=1) > 0).all())
            tops = [p['vertical_bounds_m'][1] for p in group if p['name'] == 'greenhouse_roofB_v0']
            self.assertLessEqual(float(added[:, :, 1].max()), max(tops) + .001)
            self.assertGreaterEqual(float(added[:, :, 1].min()), min(tops) - .001)


if __name__ == '__main__':
    unittest.main()

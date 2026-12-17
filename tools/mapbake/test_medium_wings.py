import unittest

import numpy as np

import medium_wings as wings


# Relative measurements from 12_12/b/463, in its roof frame.
SAMPLES = [(0, 0, 0, '03'), (-1.87, .15, 1.58, '01'),
           (-2.11, 1.71, 1.76, '02'), (-.09, 2.50, .09, '03'),
           (-2.08, 3.03, 1.75, '03'), (.01, 3.85, -.01, '01'),
           (-1.66, 4.27, 1.39, '02'), (-.92, 5.97, .77, '01'),
           (-1.90, 7.54, 1.61, '01'), (.03, 7.64, -.01, '03'),
           (-1.10, 9.00, .94, '02'), (-2.12, 10.12, 1.80, '01'),
           (.02, 10.84, .01, '01')]
# Relative measurements from 11_3/b/675, in its roof frame.
SAMPLES_2 = [(.01, -9.92, .02, '03'), (2.09, -9.28, -1.75, '01'),
             (.41, -7.86, -.35, '02'), (1.64, -7.79, -1.39, '02'),
             (2.08, -6.58, -1.74, '03'), (1.17, -4.89, -.96, '01'),
             (.54, -3.45, -.44, '02'), (2.09, -2.87, -1.75, '01'),
             (2.01, -1.44, -1.67, '03'), (1.51, -.20, -1.27, '02'),
             (0, 0, 0, '01'), (2.09, 1.06, -1.73, '03'),
             (-.06, 1.13, .05, '03')]


def fixture(samples=SAMPLES):
    parts = []
    for x, z, h, suffix in samples:
        bounds = wings.BOUNDS[suffix]
        low, side, _, high, other, _ = bounds
        outline = [(x+.541*low, z+.7*side), (x+.541*high, z+.7*side),
                   (x+.541*high, z+.7*other), (x+.541*low, z+.7*other),
                   (x+.541*low, z+.7*side)]
        parts.append(dict(name=wings.PREFIX+suffix, transform=[.541, 0, 0, .7, x, z],
                          origin_height_m=14.14+h, local_bounds_m=bounds,
                          outlines=[outline], key=str(len(parts))))
    return parts


class Field:
    def sample(self, x, z, *, raw):
        return np.full(np.asarray(x).shape, 14.5 if raw else 10.)


def supported():
    return {'wall_0': np.array([[[0, 10, -1.5], [0, 14, -1.5], [0, 10, -1.4]],
                                [[0, 10, 11.9], [0, 14, 11.9], [0, 10, 11.8]]], dtype='<f4')}


def connected():
    return {'wall_0': np.array([[[0, 10, 0], [0, 14.1, 0], [0, 10, .1]],
                                [[0, 10, 10.84], [0, 14.1, 10.84], [0, 10, 10.94]]], dtype='<f4')}


def candidate(parts, eligible=None):
    parts[0]['eligible_sheet_ids'] = eligible or [p['key'] for p in parts]
    return parts


class MediumWingsTest(unittest.TestCase):
    def test_neighbouring_walls_do_not_support_roof(self):
        parts = candidate(fixture())
        self.assertIsNone(wings.restore(parts, supported(), Field()))
        report = wings.review_skip('0_0', parts, supported(), field=Field())
        self.assertEqual('review', report['status'])
        self.assertEqual('0', report['uid'])

    def test_projection_and_repeat_collision(self):
        from shapely import union_all
        from shapely.geometry import Polygon
        parts = candidate(fixture())
        result = wings.restore(parts, connected(), Field())
        self.assertIsNotNone(result)
        self.assertIsNone(wings.review_skip('0_0', parts, connected(), field=Field()))
        roof = result['roof_0']
        self.assertEqual(np.dtype('<f4'), roof.dtype)
        self.assertGreater(len(roof), 0)
        self.assertGreater(roof[:, :, 2].max(), 10.)
        ref = min(parts, key=lambda p: p['key'])
        fit = wings._plane(ref, parts)
        expected = union_all(wings._clear_shapes(parts, connected(), reference=ref, fit=fit))
        actual = union_all([Polygon(face[:, (0, 2)]) for face in roof])
        self.assertAlmostEqual(expected.area, actual.area, places=4)
        self.assertIsNone(wings.restore(parts, {**connected(), **result}, Field()))

    def test_owner_subset_and_common_plane(self):
        parts = candidate(fixture(), ['0', '1'])
        result = wings.restore(parts, connected(), Field())
        self.assertIsNotNone(result)
        faces = result['roof_0']
        self.assertLess(faces[:, :, 2].max(), 2.)
        fit = wings._plane(min(parts, key=lambda p: p['key']), parts)
        ref = min(parts, key=lambda p: p['key'])
        xy = faces[:, :, (0, 2)]
        expected = fit[2] + (xy - ref['transform'][4:]) @ fit[0] * fit[1]
        np.testing.assert_allclose(faces[:, :, 1], expected, atol=.001)

    def test_requires_support_and_terrain(self):
        parts = candidate(fixture())
        self.assertIsNone(wings.restore(parts, {}, Field()))
        class FarField:
            def sample(self, x, z, *, raw):
                return np.full(np.asarray(x).shape, -100.)
        self.assertIsNone(wings.restore(parts, connected(), FarField()))
        report = wings.review_skip('0_0', parts, connected(), field=FarField())
        self.assertIn('terrain', report['reason'])
        floating = connected()['wall_0'].copy()
        floating[:, 0, 1] = 12.
        floating[:, 2, 1] = 12.
        self.assertIsNone(wings.restore(parts, {'wall_0': floating}, Field()))

    def test_rejects_mixed_slope_and_collision(self):
        parts = candidate(fixture())
        parts[-1]['origin_height_m'] += 1
        self.assertIsNone(wings.restore(parts, connected(), Field()))
        parts = candidate(fixture(), ['0'])
        obstruction = np.array([[[-1, 14.14, -1], [1, 14.14, -1],
                                 [0, 14.14, 1]]], dtype='<f4')
        self.assertIsNone(wings.restore(parts, {'wall_0': np.concatenate([connected()['wall_0'], obstruction])}, Field()))
        parts[1]['name'] = 'unknown'
        self.assertIsNone(wings.restore(parts, connected(), Field()))

    def test_second_roof_and_rotated_placement(self):
        parts = fixture(SAMPLES_2)
        parts.insert(0, parts.pop(10))
        rotation = np.array([[0., 1.], [-1., 0.]])
        for part in parts:
            t = np.asarray(part['transform'], dtype=float)
            t[:4] = (t[:4].reshape(2, 2) @ rotation).reshape(4)
            t[4:] = t[4:] @ rotation + [200., 300.]
            part['transform'] = t.tolist()
            part['outlines'] = [(np.asarray(ring) @ rotation + [200., 300.]).tolist()
                                for ring in part['outlines']]
        candidate(parts)
        self.assertIsNotNone(wings._plane(parts[0], parts))
        result = wings.restore(parts, {}, Field())
        self.assertIsNone(result)

    def test_rejects_wrong_layout(self):
        parts = fixture()
        self.assertIsNone(wings.restore(parts[:-1], {}, None))
        parts[1]['transform'][0] = -1
        self.assertIsNone(wings.restore(parts, {}, None))
        parts = fixture()
        parts[7]['transform'][5] += 3
        self.assertIsNone(wings.restore(parts, {}, None))

    def test_rejects_wrong_map_and_mixed_families(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        parts = fixture()
        models = {i: {'name': part['name']} for i, part in enumerate(parts)}
        rows = [(str(i), [i]) for i in range(len(parts))]
        job = {'instances': rows, 'families': [[str(i)] for i in range(len(parts))]}
        snapshot = SimpleNamespace(slug='other', models=models, jobs={'0_0': job})
        self.assertEqual([], list(wings.collect(snapshot)))
        snapshot.slug = 'sanhok'
        with patch.object(wings, 'instance_record', side_effect=lambda row, model, key: parts[row[0]]):
            groups = list(wings.collect(snapshot))
            self.assertEqual(1, len(groups))
            self.assertEqual(13, len(groups[0][1][0]['eligible_sheet_ids']))
            models[99] = {'name': 'unrelated'}
            job['instances'].append(('other', [99]))
            job['families'][0].append('other')
            groups = list(wings.collect(snapshot))
            self.assertEqual(1, len(groups))
            self.assertNotIn('0', groups[0][1][0]['eligible_sheet_ids'])

    def test_split_owners_keep_shared_references(self):
        from types import SimpleNamespace
        from unittest.mock import patch
        parts = fixture()
        models = {i: {'name': part['name']} for i, part in enumerate(parts)}
        def job(indices):
            return {'instances': [(str(i), [i]) for i in indices],
                    'families': [[str(i)] for i in indices]}
        snapshot = SimpleNamespace(slug='sanhok', models=models,
                                   jobs={'0_0': job(range(7)), '1_0': job(range(7, 13))})
        with patch.object(wings, 'instance_record', side_effect=lambda row, model, key: parts[row[0]]):
            groups = dict(wings.collect(snapshot))
        self.assertEqual({'0_0', '1_0'}, set(groups))
        self.assertEqual(7, len(groups['0_0'][0]['eligible_sheet_ids']))
        self.assertEqual(6, len(groups['1_0'][0]['eligible_sheet_ids']))
        self.assertEqual(13, len(groups['0_0']))
        self.assertEqual(13, len(groups['1_0']))
        self.assertEqual('0', groups['0_0'][0]['key'])
        self.assertEqual('10', groups['1_0'][0]['key'])


if __name__ == '__main__':
    unittest.main()

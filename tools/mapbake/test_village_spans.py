import unittest

import numpy as np
import town_spans
import village_spans as spans


def sample_parts():
    frames = [
        (town_spans.L04, (.168, -.628, .628, .168, 2258.26, 3839.78), 1.37),
        (town_spans.L04, (-.168, .628, .628, .168, 2267.93, 3803.69), 1.37),
        (town_spans.L01, (.966, .259, -.259, .966, 2263.09, 3821.73), 1.09),
        (town_spans.L01, (-.966, -.259, .259, -.966, 2263.09, 3821.73), 1.09),
    ]
    return [dict(name=name, transform=frame, origin_height_m=height,
                 local_bounds_m=town_spans.BOUNDS[name]) for name, frame, height in frames]


class SurveyField:
    def sample(self, east, south, *, raw=False):
        axis = np.array([-.259, .966]); axis /= np.linalg.norm(axis)
        station = np.dot(np.array([east, south]) - [2263.09, 3821.73], axis)
        ground = np.interp(station, [-43, -25, 0, 25, 43],
                           [3.301, 1.75, -.26, .9, 1.303])
        return 1.8 if raw and abs(station) < 36 else ground


class VillageSpansTest(unittest.TestCase):
    def test_exact_pure_family_and_exclusions(self):
        parts = sample_parts()
        self.assertTrue(spans.matches('rondo', parts))
        self.assertFalse(spans.matches('taego', parts))
        self.assertFalse(spans.matches('rondo', parts[:-1]))
        self.assertFalse(spans.matches('rondo', parts + [dict(parts[0], name='other')]))
        moved = [dict(p) for p in parts]
        moved[0]['transform'] = (*parts[0]['transform'][:4], 2259.0, 3839.78)
        self.assertFalse(spans.matches('rondo', moved))
        self.assertFalse(town_spans.matches('rondo', parts))
        previous = [dict(p, transform=(*p['transform'][:4], 3028.64, 3247.41)) for p in parts]
        self.assertFalse(spans.matches('rondo', previous))

    def test_open_span_grounded_and_finite(self):
        old = {'wall_0': np.ones((1, 3, 3))}
        result = spans.build(sample_parts(), old, SurveyField())
        self.assertIsNotNone(result)
        self.assertEqual({'deck_0'}, set(result))
        faces = result['deck_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertTrue(np.isfinite(faces).all())
        self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                 faces[:, 2]-faces[:, 0]), axis=1) > 1e-5).all())
        axis = np.array([-.259, .966]); axis /= np.linalg.norm(axis)
        stations = (faces[:, :, [0, 2]] - [2263.09, 3821.73]) @ axis
        for station, height in [(-43, 3.301), (-25, 1.85), (0, 1.85),
                                (25, 1.85), (43, 1.303)]:
            heights = faces[:, :, 1][abs(stations-station) < .02]
            self.assertTrue(len(heights))
            self.assertAlmostEqual(height, heights.max(), delta=.01)
        self.assertIsNone(spans.build(sample_parts(), {}, SurveyField()))
        bad = sample_parts(); bad[0]['origin_height_m'] += 1
        self.assertIsNone(spans.build(bad, old, SurveyField()))
        class Buried:
            def sample(self, east, south, *, raw=False): return 8.
        self.assertIsNone(spans.build(sample_parts(), old, Buried()))


class OfflineVillageSpansTest(unittest.TestCase):
    def _check_ends(self, faces, field, *, origin, ends):
        axis = np.array([-.259, .966]); axis /= np.linalg.norm(axis)
        origin = np.array(origin)
        for station in ends:
            point = origin + station*axis
            near = np.linalg.norm(faces[:, :, [0, 2]]-point, axis=2) < .02
            self.assertAlmostEqual(field.sample(*point), faces[:, :, 1][near].max(), delta=.01)

    def _check_group(self, tile, group, *, field):
        if tile not in ('8_14', '25_13'):
            self.assertFalse(spans.matches('rondo', group), tile)
            if tile == '11_12':
                self.assertTrue(town_spans.matches('rondo', group))
            return
        self.assertTrue(spans.matches('rondo', group))
        faces = spans.build(group, {'wall_0': np.ones((1, 3, 3))}, field)['deck_0']
        # Four triangles apiece for the surface, soffit and sides, plus both ends.
        sections = 6 if tile == '8_14' else 7
        self.assertEqual((12 * sections + 8, 3, 3), faces.shape)
        self.assertTrue(np.isfinite(faces).all())
        origin, ends = ((6516.47, 3560.65), (-20, 32)) if tile == '25_13' else (
            (2263.09, 3821.73), (-43, 43))
        self._check_ends(faces, field, origin=origin, ends=ends)

    def test_survey_and_exclusions(self):
        import json
        from pathlib import Path
        from engine.normalize import instance_record
        from tiled_pipeline import packed_map

        root = Path('target/atlas-input/rondo')
        if not (root / 'prepass.json').exists():
            self.skipTest('offline Rondo source missing')
        data = json.loads((root / 'prepass.json').read_bytes())['data']

        def read(filename, span):
            with (root / filename).open('rb') as stream:
                stream.seek(span[0])
                return json.loads(stream.read(span[1]))

        models = {}
        for span in data['models']['blocks'].values():
            models.update(read('models.pack', span))
        jobs = {job['id']: job['span'] for job in data['jobs']}
        field = packed_map.open_field(root, data['field'])
        for tile, uid in [('8_14', '8_14/b/0'), ('25_13', '25_13/b/138'),
                          ('12_13', '12_13/b/49'),
                          ('11_12', '11_12/b/21')]:
            job = read('jobs.pack', jobs[tile]); rows = dict(job['instances'])
            family = next(f for f in job['families'] if uid in f)
            group = [instance_record(rows[u], models[rows[u][0]], key=u) for u in family]
            self._check_group(tile, group, field=field)


def old_parts():
    frames = [(town_spans.OLD, (-.259, .966, -.966, -.259, 6516.47, 3560.65), 1.25),
              (town_spans.L04, (-.168, .628, .647, .173, 6519.65, 3548.72), 1.99),
              (town_spans.L04, (.168, -.628, -.647, -.173, 6513.26, 3572.58), 1.99)]
    return [dict(name=n, transform=f, origin_height_m=h, local_bounds_m=town_spans.BOUNDS[n])
            for n, f, h in frames]


class OldField:
    def sample(self, east, south, *, raw=False):
        axis = np.array([-.259, .966]); axis /= np.linalg.norm(axis)
        d = np.dot(np.array([east, south]) - [6516.47, 3560.65], axis)
        ground = np.interp(d, [-39, -16, 0, 16, 20, 24, 28, 32],
                           [2.12, 2.08, 1.72, 2.37, 2.52, 2.64, 2.73, 2.78])
        return 2.5 if raw and abs(d) < 22 else ground


class ChangedField:
    def __init__(self, mode):
        self.mode = mode
        self.axis = np.array([-.259, .966]); self.axis /= np.linalg.norm(self.axis)
        self.origin = np.array([6516.47, 3560.65])

    def sample(self, east, south, *, raw=False):
        station = np.dot(np.array([east, south])-self.origin, self.axis)
        if self.mode == 'bank' and raw and abs(station+39) < .1:
            return 10.
        if self.mode == 'deck' and raw and abs(station-16) < .1:
            return 10.
        if self.mode == 'obstruction' and not raw and abs(station-10) < .1:
            return 10.
        return OldField().sample(east, south, raw=raw)


class OldVillageSpansTest(unittest.TestCase):
    def test_rejects_inconsistent_survey(self):
        for mode in ('bank', 'deck', 'obstruction'):
            with self.subTest(mode=mode):
                self.assertIsNone(spans.build(old_parts(), {'wall_0': np.ones((1, 3, 3))},
                                              ChangedField(mode)))

    def test_asymmetric_banks_and_rejections(self):
        parts = old_parts()
        self.assertTrue(spans.matches('rondo', parts))
        self.assertFalse(town_spans.matches('rondo', parts))
        self.assertFalse(spans.matches('rondo', parts + [dict(parts[0], name='other')]))
        out = spans.build(parts, {'wall_0': np.ones((1, 3, 3))}, OldField())
        self.assertIsNotNone(out)
        faces = out['deck_0']
        axis = np.array([-.259, .966]); axis /= np.linalg.norm(axis)
        stations = (faces[:, :, [0, 2]] - [6516.47, 3560.65]) @ axis
        # The northern sidewalk and hedge sit on bare ground, outside the span.
        self.assertGreaterEqual(stations.min(), -20.01)
        for station, height in [(-20, 2.09), (-16, 2.47), (0, 2.47),
                                (16, 2.47), (20, 2.57), (24, 2.69),
                                (28, 2.78), (32, 2.78)]:
            self.assertAlmostEqual(height, faces[:, :, 1][abs(stations-station)<.02].max(), delta=.02)
        self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                 faces[:, 2]-faces[:, 0]), axis=1) > 1e-5).all())
        class Buried:
            def sample(self, east, south, *, raw=False): return 8.
        self.assertIsNone(spans.build(parts, {'wall_0': np.ones((1, 3, 3))}, Buried()))

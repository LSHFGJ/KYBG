import unittest
import numpy as np
import town_spans as spans


def parts():
    origin = (6673.18, 3560.72)
    a = (.906, -.423, .423, .906)
    transforms = [(*a, *origin), (*(-v for v in a), *origin)]
    bounds = [spans.BOUNDS[spans.L01], spans.BOUNDS[spans.L02]]
    items = []
    for name, box in zip((spans.L01, spans.L02), bounds):
        for transform in transforms:
            items.append(dict(name=name, transform=transform, local_bounds_m=box,
                              origin_height_m=3.57))
    for transform, height in [((-.275, -.589, -.589, .275, 6683.03, 3581.84), 3.57),
                              ((.275, .589, .589, -.275, 6663.34, 3539.61), 3.55)]:
        items.append(dict(name=spans.L03, transform=transform,
                          local_bounds_m=spans.BOUNDS[spans.L03], origin_height_m=height))
    return items


class Field:
    def sample(self, east, south, raw=False):
        d = ((east - 6673.18)*.423 + (south - 3560.72)*.906)
        if abs(d) < 40:
            return 4.0 if raw else 3.0
        return 2.38 if d < 0 else 3.40


class TownSpansTest(unittest.TestCase):
    def test_complete_reviewed_family_only(self):
        p = parts()
        self.assertTrue(spans.matches('rondo', p))
        self.assertFalse(spans.matches('taego', p))
        self.assertFalse(spans.matches('rondo', p[:-1]))
        self.assertFalse(spans.matches('rondo', p + [p[0]]))
        moved = [dict(x) for x in p]
        moved[-1] = dict(moved[-1], transform=(*moved[-1]['transform'][:4], 6664., 3539.61))
        self.assertFalse(spans.matches('rondo', moved))

    def test_open_deck_joins_road_and_has_no_degenerate_faces(self):
        result = spans.build(parts(), {'wall_0': np.ones((1, 3, 3))}, Field())
        self.assertEqual({'deck_0'}, set(result))
        faces = result['deck_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertTrue(np.isfinite(faces).all())
        self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                 faces[:, 2]-faces[:, 0]), axis=1) > 1e-5).all())
        axis = np.array([.423, .906]); axis /= np.linalg.norm(axis)
        station = (faces[:, :, [0, 2]] - [6673.18, 3560.72]) @ axis
        self.assertAlmostEqual(-50, station.min(), delta=.01)
        self.assertAlmostEqual(50, station.max(), delta=.01)
        for pos, expected in [(-50, 2.38), (-35, 4.04), (0, 4.04), (35, 4.04), (50, 3.4)]:
            near = np.abs(station - pos) < .01
            self.assertAlmostEqual(expected, faces[:, :, 1][near].max(), delta=.02)

    def test_bad_dimensions_or_inconsistent_road_declines(self):
        p = parts()
        p[0] = dict(p[0], origin_height_m=9.)
        self.assertIsNone(spans.build(p, {'wall_0': np.ones((1, 3, 3))}, Field()))
        class BadField:
            def sample(self, east, south, raw=False): return 30.
        self.assertIsNone(spans.build(parts(), {'wall_0': np.ones((1, 3, 3))}, BadField()))
        self.assertIsNone(spans.build(parts(), {}, Field()))

class SurveyedTownSpansTest(unittest.TestCase):
    def _check_existing(self, group, faces, field):
        frame, height = spans._site(group)
        axis = np.asarray(frame[2:4]); axis /= np.linalg.norm(axis)
        side = np.array([axis[1], -axis[0]])
        for station in np.r_[np.arange(-50., -34.99, 1.25), np.arange(35., 50.01, 1.25)]:
            for offset in (-3.64, -1.82, 0., 1.82, 3.64):
                point = np.asarray(frame[4:]) + station*axis + offset*side
                heights = _surface_heights(faces, point)
                self.assertTrue(heights, (frame[4:], station, offset))
                self.assertLessEqual(field.sample(*point) - max(heights), .02,
                                     (frame[4:], station, offset))
        for station in (-20., 0., 20.):
            for offset in (-3., 0., 3.):
                point = np.asarray(frame[4:]) + station*axis + offset*side
                self.assertAlmostEqual(height+.47, max(_surface_heights(faces, point)), delta=.005)

    def _check_narrow(self, group, faces, field):
        name, frame, _, end_height, inner, outer = spans._narrow_site(group)
        axis = np.asarray(frame[2:4] if name == spans.L01 else frame[:2])
        axis /= np.linalg.norm(axis)
        side = np.array([axis[1], -axis[0]])
        origin = np.asarray(frame[4:])
        stations = (faces[:, :, [0, 2]] - origin) @ axis
        self.assertAlmostEqual(-outer, stations.min(), delta=.01)
        self.assertAlmostEqual(outer, stations.max(), delta=.01)
        for station in (-inner, 0., inner):
            near = np.abs(stations-station) < .01
            self.assertAlmostEqual(end_height + .48, faces[:, :, 1][near].max(), delta=.01)
        for station in np.arange(-outer, outer+.01, 2.5):
            for offset in (-3., 0., 3.):
                point = origin + station*axis + offset*side
                heights = _surface_heights(faces, point)
                self.assertTrue(heights, (origin, station, offset))
                self.assertLessEqual(field.sample(*point) - max(heights), .12,
                                     (origin, station, offset))
        for sign in (-1, 1):
            point = origin + sign*outer*axis
            self.assertAlmostEqual(field.sample(*point), max(_surface_heights(faces, point)), delta=.01)

    def test_real_groups_and_terrain(self):
        import json
        from pathlib import Path
        from engine.normalize import instance_record
        from tiled_pipeline import packed_map

        root = Path('target/atlas-input/rondo')
        if not (root / 'prepass.json').exists():
            self.skipTest('offline Rondo source missing')
        data = json.loads((root / 'prepass.json').read_bytes())['data']
        def read(file, span):
            with (root / file).open('rb') as stream:
                stream.seek(span[0])
                return json.loads(stream.read(span[1]))
        models = {}
        for span in data['models']['blocks'].values():
            models.update(read('models.pack', span))
        field = packed_map.open_field(root, data['field'])
        jobs = {j['id']: j['span'] for j in data['jobs']}
        for tile, uid in [('26_13', '26_13/b/1'), ('24_10', '24_10/b/10'),
                          ('12_13', '12_13/b/49'), ('11_12', '11_12/b/21'),
                          ('30_10', '30_10/b/4')]:
            job = read('jobs.pack', jobs[tile]); rows = dict(job['instances'])
            family = next(f for f in job['families'] if uid in f)
            group = [instance_record(rows[u], models[rows[u][0]], key=u) for u in family]
            if tile == '12_13':
                self.assertFalse(spans.matches('rondo', group))
                continue
            self.assertTrue(spans.matches('rondo', group))
            self.assertFalse(spans.matches('vikendi', group))
            old = {'wall_0': np.ones((1, 3, 3))}
            out = spans.build(group, old, field)
            self.assertIsNotNone(out, tile)
            self.assertEqual({'deck_0'}, set(out))
            self.assertFalse(spans.matches('rondo', group + [dict(group[0], name='unrelated')]))
            self.assertFalse(spans.matches('rondo', group[:-1]))
            faces = out['deck_0']
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.isfinite(faces).all())
            area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue((area > 1e-5).all())
            if tile in ('11_12', '30_10'):
                self._check_narrow(group, faces, field)
                bad = [dict(p) for p in group]
                bad[0]['origin_height_m'] += 1.
                self.assertIsNone(spans.build(bad, old, field))
                continue
            self._check_existing(group, faces, field)


def _surface_heights(faces, point):
    heights = []
    for tri in faces:
        xy = tri[:, [0, 2]].astype(float)
        mat = np.stack((xy[1]-xy[0], xy[2]-xy[0]), axis=1)
        if abs(np.linalg.det(mat)) < 1e-8:
            continue
        u, v = np.linalg.solve(mat, point-xy[0])
        if u >= -.0001 and v >= -.0001 and u+v <= 1.0001:
            heights.append(float(tri[0, 1] + u*(tri[1, 1]-tri[0, 1]) + v*(tri[2, 1]-tri[0, 1])))
    return heights


if __name__ == '__main__':
    unittest.main()

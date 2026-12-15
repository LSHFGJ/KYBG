import json
from pathlib import Path
import unittest
from unittest.mock import patch

import numpy as np
from shapely.geometry import LineString, Point, Polygon
import quay_cranes as q


def minimal(pair):
    return [{'name': name, 'transform': list(t)} for name, t in zip((q.BASE, q.TOP), pair[:2])]


def horizontal_cover(faces, point, height):
    return any(np.allclose(face[:, 1], height, atol=.015, rtol=0)
               and Polygon(face[:, (0, 2)]).area > .0001
               and Polygon(face[:, (0, 2)]).covers(Point(*point)) for face in faces)


def crossing(faces, height, line):
    for face in faces:
        hits = []
        for a, b in zip(face, np.roll(face, -1, axis=0)):
            if (a[1]-height) * (b[1]-height) < 0:
                t = (height-a[1]) / (b[1]-a[1])
                hits.append((a + t*(b-a))[[0, 2]])
        if len(hits) == 2 and LineString(hits).intersects(line):
            return True
    return False


def plates(layers, point):
    return [face for arr in layers.values() for face in arr
            if np.ptp(face[:, 1]) < .001 and 28 < face[0, 1] < 37
            and Polygon(face[:, (0, 2)]).area > .0001
            and Polygon(face[:, (0, 2)]).covers(point)]


def actual_group(tile, key):
    from tiled_pipeline import packed_map, architecture
    from tiled_pipeline.resources import bounds, parse_key
    from rebuild import _faces
    root = Path('target/atlas-input/taego')
    data = json.loads((root / 'prepass.json').read_bytes())['data']
    models = {}
    with (root / 'models.pack').open('rb') as stream:
        for start, size in data['models']['blocks'].values():
            stream.seek(start)
            models.update(json.loads(stream.read(size)))
    job = next(j for j in data['jobs'] if j['id'] == tile)
    with (root / 'jobs.pack').open('rb') as stream:
        stream.seek(job['span'][0])
        raw = json.loads(stream.read(job['span'][1]))
    field = packed_map.open_field(root, data['field'])
    family = next(f for f in raw['families'] if key in f)
    keep = set(family)
    source = {**raw, 'families': [family], 'instances': [r for r in raw['instances'] if r[0] in keep], 'rock_outlines': []}
    actual = architecture.realize(source, models, bounds(parse_key(tile), field.origin))
    body = architecture.geometry(actual, field)
    group = body['groups'][0]
    old = _faces([n for n in body['nodes'] if n['group'] == group['id']], ([group], field))
    return group['parts'], old, field


class PortableTest(unittest.TestCase):
    def test_only_known_complete_pairs(self):
        for pair in q.PAIRS:
            parts = minimal(pair)
            self.assertTrue(q.matches('taego', parts))
            self.assertFalse(q.matches('rondo', parts))
            self.assertFalse(q.matches('taego', parts + [{'name': 'unrelated', 'transform': [1, 0, 0, 1, 0, 0]}]))
            self.assertIsNone(q.build(parts, {}, None))
        parts = minimal(q.PAIRS[0])
        parts[1]['transform'][4] += 1
        self.assertFalse(q.matches('taego', parts))

    def test_grounded_open_frame_without_local_assets(self):
        parts = minimal(q.PAIRS[0])
        for part in parts:
            part['origin_height_m'] = 2.91
            part['local_bounds_m'] = q.east_quay.BOUNDS[part['name']]
            lo, hi = np.array(part['local_bounds_m'])[[2, 5]] + 2.91
            part['vertical_bounds_m'] = [lo, hi]
        class Field:
            def sample(self, east, south, *, raw=False):
                return 2.0
        old = {'wall_0': np.array([[[5292, 2.76, 1336], [5293, 2.76, 1336],
                                     [5292, 3, 1336]]]),
               'slab_0': np.array([[[5292, 5.76, 1336], [5293, 5.76, 1336],
                                     [5292, 5.76, 1337]]])}
        with patch.object(q.east_quay, '_counterweight', return_value=np.empty((0, 3, 3))):
            result = q.build(parts, old, Field())
            class DeepField:
                def sample(self, east, south, *, raw=False):
                    return 0.0
            self.assertIsNone(q.build(parts, old, DeepField()))
            self.assertIsNone(q.build(parts, {'wall_0': old['wall_0']}, Field()))
        self.assertIsNotNone(result)
        self.assertLessEqual(float(result['wall_0'][:, :, 1].min()), 2.0)
        self.assertFalse(horizontal_cover(result['wall_0'], (5292.5, 1336.04), 5.76))


@unittest.skipUnless(Path('target/atlas-input/taego/prepass.json').exists(), 'offline source missing')
class ActualTest(unittest.TestCase):
    def test_real_group_and_mixed_exception(self):
        parts, old, field = actual_group('20_5', '20_5/b/16')
        self.assertTrue(q.matches('taego', parts))
        self.assertFalse(q.matches('taego', parts + parts[:1]))
        output = q.build(parts, old, field)
        self.assertIsNotNone(output)
        point = Point(5290.51, 1326)
        self.assertTrue(plates(old, point))
        self.assertFalse(plates(output, point))
        self.assertLessEqual(float(output['wall_0'][:, :, 1].min()), 2.88)
        self.assertLessEqual(float(output['wall_0'][:, :, 1].max()), 46.11)
        faces = output['wall_0']
        center = (5292.5, 1336.04)
        self.assertTrue(horizontal_cover(old['slab_0'], center, 5.76))
        self.assertFalse(horizontal_cover(faces, center, 5.76))
        self.assertFalse(horizontal_cover(faces, center, 2.76))
        self.assertFalse(crossing(faces, 4., LineString([(5289, 1336.04), (5296, 1336.04)])))
        for x, z in ((5286.7, 1333.99), (5298.3, 1333.99),
                     (5286.7, 1338.09), (5298.3, 1338.09)):
            nearby = faces[np.all(np.abs(faces[:, :, 0]-x) < .3, axis=1) &
                           np.all(np.abs(faces[:, :, 2]-z) < .3, axis=1)]
            self.assertTrue(len(nearby), (x, z))
            self.assertLessEqual(float(nearby[:, :, 1].min()), float(field.sample(x, z)) + .01)

    def test_second_crane_and_real_mixed_group(self):
        parts, old, field = actual_group('24_5', '24_5/b/10')
        output = q.build(parts, old, field)
        self.assertIsNotNone(output)
        point = (6244.8, 1360.76)
        self.assertTrue(horizontal_cover(old['slab_0'], point, 5.43))
        self.assertFalse(horizontal_cover(output['wall_0'], point, 5.43))
        self.assertFalse(crossing(output['wall_0'], 3.68,
                                  LineString([(6244.8, 1358.76), (6244.8, 1362.76)])))
        mixed, old, field = actual_group('20_5', '20_5/b/15')
        self.assertFalse(q.matches('taego', mixed))
        self.assertIsNone(q.build(mixed, old, field))

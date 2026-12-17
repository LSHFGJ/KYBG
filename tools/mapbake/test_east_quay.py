import json
import copy
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline import packed_map
from shapely.geometry import LineString, Point, Polygon

import east_quay


def crossing_at_height(faces, height, point, *, tolerance=.05):
    for face in faces:
        hits = []
        for a, b in zip(face, np.roll(face, -1, axis=0)):
            if (a[1] - height) * (b[1] - height) < 0:
                t = (height-a[1])/(b[1]-a[1])
                hits.append((a + t*(b-a))[[0, 2]])
        if len(hits) == 2 and LineString(hits).distance(Point(*point)) < tolerance:
            return True
    return False


def actual_group(key='23_5/b/1147'):
    root = Path('target/atlas-input/taego')
    data = json.loads((root / 'prepass.json').read_bytes())['data']
    models = {}
    with (root / 'models.pack').open('rb') as stream:
        for offset, size in data['models']['blocks'].values():
            stream.seek(offset)
            models.update(json.loads(stream.read(size)))
    job = next(j for j in data['jobs'] if j['id'] == '23_5')
    with (root / 'jobs.pack').open('rb') as stream:
        stream.seek(job['span'][0])
        raw = json.loads(stream.read(job['span'][1]))
    rows = dict(raw['instances'])
    keys = next(f for f in raw['families'] if key in f)
    parts = [instance_record(rows[k], models[rows[k][0]], key=k) for k in keys]
    return parts, packed_map.open_field(root, data['field'])


@unittest.skipUnless(Path('target/atlas-input/taego/prepass.json').exists(), 'offline source missing')
class EastQuayTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts, cls.field = actual_group()
        cls.other, _ = actual_group('23_5/b/1151')

    def test_whitelist(self):
        minimal = [{'name': p['name'], 'transform': p['transform']} for p in self.parts]
        self.assertEqual(14, len(minimal))
        self.assertTrue(east_quay.matches('taego', minimal))
        self.assertFalse(east_quay.matches('rondo', minimal))
        self.assertFalse(east_quay.matches('taego', minimal[:-1]))
        changed = [dict(p) for p in minimal]
        changed[0]['transform'] = [*changed[0]['transform'][:4], 0, 0]
        self.assertFalse(east_quay.matches('taego', changed))
        pair = [p for p in minimal if 'BigDock' in p['name']][:2]
        self.assertFalse(east_quay.matches('taego', pair))

    def test_rebuild_decks_and_preserve_isolated_crane(self):
        output = east_quay.build(self.parts, {'roof_5': np.ones((1, 3, 3))}, self.field)
        self.assertIsNotNone(output)
        deck = output['deck_0']
        self.assertAlmostEqual(5.32, float(deck[:, :, 1].max()), delta=.02)
        self.assertLess(float(deck[:, :, 1].min()), 5.32)
        self.assertEqual({'deck_0', 'wall_0'}, set(output))
        walls = output['wall_0']
        crane = walls[walls[:, :, 1].min(axis=1) > 30]
        self.assertGreater(len(crane), 100)
        self.assertLess(float(crane[:, :, 0].min()), 6090.0)
        self.assertGreater(float(crane[:, :, 0].max()), 6111.5)
        self.assertGreater(float(crane[:, :, 1].max()), 48.0)
        self.assertLessEqual(float(crane[:, :, 1].max()), 48.33)
        for height in (6.5, 8.5, 12):
            self.assertFalse(crossing_at_height(walls, height, (6106.62, 1424.92)))
        for x, z, height in ((6107, 1393, 5.32), (6116, 1329, 3.3)):
            hits = [face for face in deck if np.allclose(face[:, 1], height, atol=.02)
                    and Polygon(face[:, (0, 2)]).covers(Point(x, z))]
            self.assertTrue(hits, (x, z))
        overhead = [face for faces in output.values() for face in faces
                    if face[:, 1].min() > 6.4 and face[:, 1].max() < 30
                    and Polygon(face[:, (0, 2)]).area > .0001
                    and Polygon(face[:, (0, 2)]).covers(Point(6107, 1393))]
        self.assertFalse(overhead)
        gap = Point(6116, 1350)
        self.assertFalse(any(Polygon(face[:, (0, 2)]).covers(gap) for face in deck
                             if Polygon(face[:, (0, 2)]).area > .0001))
        self.assertFalse(any(Polygon(face[:, (0, 2)]).covers(gap) for face in walls
                             if Polygon(face[:, (0, 2)]).area > .0001))
        for x, z, height in ((6107, 1393, 5.3), (6116, 1329, 3.3)):
            self.assertAlmostEqual(height, float(self.field.sample(x, z, raw=True)), delta=.15)
        for faces in output.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.isfinite(faces).all())
            normals = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
            self.assertTrue(np.all(np.linalg.norm(normals, axis=1) > 0))

    def test_reject_invalid_source_dimensions(self):
        parts = [dict(part) for part in self.parts]
        parts[0]['origin_height_m'] = float('nan')
        self.assertIsNone(east_quay.build(parts, {'roof_5': []}, self.field))
        self.assertIsNone(east_quay.build(self.parts, {}, self.field))

    def test_second_family_rebuild(self):
        minimal = [{'name': p['name'], 'transform': p['transform']} for p in self.other]
        self.assertEqual(18, len(minimal))
        self.assertTrue(east_quay.matches('taego', minimal))
        self.assertFalse(east_quay.matches('rondo', minimal))
        self.assertFalse(east_quay.matches('taego', minimal[:-1]))
        altered = copy.deepcopy(minimal)
        altered[0]['transform'][4] += 1
        self.assertFalse(east_quay.matches('taego', altered))
        output = east_quay.build(self.other, {'roof_5': np.ones((1, 3, 3))}, self.field)
        self.assertIsNotNone(output)
        self.assertEqual({'wall_0', 'deck_0'}, set(output))
        wall, deck = output['wall_0'], output['deck_0']
        for x, z, y in ((6048, 1455, 5.32), (6001, 1393, 5.32), (6030, 1329, 3.3)):
            self.assertTrue(any(np.allclose(face[:, 1], y, atol=.02) and
                Polygon(face[:, (0, 2)]).covers(Point(x, z)) for face in deck))
        for y in (-21.78, 4.97):
            self.assertTrue(any(np.allclose(face[:, 1], y, atol=.02) and
                Polygon(face[:, (0, 2)]).covers(Point(6048, 1455)) for face in wall))
        overhead = [face for faces in output.values() for face in faces
                    if face[:, 1].min() > 6.4 and face[:, 1].max() < 30
                    and Polygon(face[:, (0, 2)]).area > .0001
                    and Polygon(face[:, (0, 2)]).covers(Point(6048, 1455))]
        self.assertFalse(overhead)
        for x, z, y in ((6048.58, 1380.69, 31.3), (6000.26, 1453.73, 31.16)):
            self.assertTrue(crossing_at_height(wall, y, (x, z), tolerance=.22))
        self.assertGreater(float(wall[:, :, 1].max()), 48.3)
        self.assertLess(float(wall[:, :, 1].max()), 48.6)
        for faces in output.values():
            cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
            self.assertTrue(np.isfinite(faces).all())
            self.assertTrue(np.all(np.linalg.norm(cross, axis=1) > 0))

    def test_second_family_source_and_original_roof(self):
        self.assertAlmostEqual(5.3, float(self.field.sample(6048, 1455, raw=True)), delta=.1)
        self.assertLess(float(self.field.sample(6048, 1455)), 5.0)
        path = Path('target/atlas-glb/taego/tiles/23_5.glb')
        if not path.exists():
            self.skipTest('original tile missing')
        from mesh_io import read_mesh
        roofs = read_mesh(path.read_bytes())['roof_5']
        hits = [face for face in roofs if Polygon(face[:, (0, 2)]).covers(Point(6048, 1455))]
        self.assertTrue(any(abs(float(f[:, 1].mean())-31.42) < .03 for f in hits))

    def test_section_backed_bodies_and_fail_closed(self):
        output = east_quay.build(self.parts, {'roof_5': np.ones((1, 3, 3))}, self.field)
        wall = output['wall_0']
        # Extend the common cut area from the source bottom to the deck bottom.
        big = wall[(wall[:, :, 0].min(axis=1) >= 6104.30) &
                   (wall[:, :, 0].max(axis=1) <= 6111.02) &
                   (wall[:, :, 2].min(axis=1) >= 1372.84) &
                   (wall[:, :, 2].max(axis=1) <= 1413.86)]
        self.assertAlmostEqual(-21.78, float(big[:, :, 1].min()), delta=.01)
        self.assertAlmostEqual(4.97, float(big[:, :, 1].max()), delta=.01)
        for point, low, top in (((6107, 1393), -21.78, 4.97),
                                ((6105, 1502), -21.78, 4.97),
                                ((6116, 1329), -11.12, 3.08)):
            for height in (low, top):
                self.assertTrue(any(np.allclose(face[:, 1], height, atol=.02) and
                    Polygon(face[:, (0, 2)]).covers(Point(*point)) for face in wall),
                    (point, height))
        self.assertLess(float(self.field.sample(6107, 1393)), 4.97)
        changed = copy.deepcopy(self.parts)
        next(p for p in changed if p['name'] == east_quay.DOCK3)['sections'] = []
        self.assertIsNone(east_quay.build(changed, {'roof_5': [1]}, self.field))
        changed = copy.deepcopy(self.parts)
        next(p for p in changed if p['name'] == east_quay.TOP)['sections'][2]['segments'] = []
        self.assertIsNone(east_quay.build(changed, {'roof_5': [1]}, self.field))


if __name__ == '__main__':
    unittest.main()

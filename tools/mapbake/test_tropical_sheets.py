import copy
import json
from pathlib import Path
from types import SimpleNamespace
import unittest

import numpy as np
from survey import heights
from shapely import union_all
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
from tiled_pipeline import packed_map
from tiled_pipeline.model_blocks import read_slice
from mesh_io import read_mesh
import tropical_sheets as subject

ROOT = Path('target/atlas-input/sanhok')
TILES = Path('target/atlas-glb/sanhok/tiles')


class FlatField:
    def sample(self, x, z, *, raw=False):
        return 0.


@unittest.skipUnless((ROOT / 'prepass.json').is_file() and (TILES / '4_12.glb').is_file()
                     and (TILES / '7_6.glb').is_file(), 'requires offline Sanhok data')
class TropicalSheetsTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
        models = {}
        for span in data['models']['blocks'].values():
            models.update(read_slice(ROOT / 'models.pack', span))
        cls.field = packed_map.open_field(ROOT, data['field'])
        cls.groups = {}
        jobs = {}
        for tile in ('4_12', '7_6', '7_7', '12_13'):
            span = next(j['span'] for j in data['jobs'] if j['id'] == tile)
            job = read_slice(ROOT / 'jobs.pack', span)
            jobs[tile] = job
        snapshot = SimpleNamespace(slug='sanhok', jobs=jobs, models=models)
        cls.candidates = list(subject.collect(snapshot))
        cls.groups = dict(cls.candidates)

    def layers(self, tile):
        if tile != '12_13':
            return read_mesh((TILES / (tile + '.glb')).read_bytes())
        # This dock is split into its component buildings before adding panels.
        import dock_complex
        from test_dock_complex import actual_group
        parts, field = actual_group()
        return dock_complex.build(parts, {'wall_0': np.ones((1, 3, 3))}, field)

    def test_cross_tile_posts_and_separate_warehouses_are_matched_once(self):
        from collections import Counter
        self.assertEqual(Counter(k for k, _ in self.candidates),
                         {'7_7': 4, '7_6': 1, '4_12': 1, '12_13': 2})
        posts = [p['key'] for _, parts in self.candidates for p in parts if p['name'] == subject.POST]
        self.assertEqual(112, len(set(posts)))

    def test_roof_fragments_rest_on_ribs_bearing_on_confirmed_feet(self):
        for tile, parts in self.candidates:
            with self.subTest(tile=tile):
                layers = self.layers(tile)
                frame = subject._frame(parts)
                source = unary_union(subject._patches(parts, frame))
                self.assertLess(source.intersection(subject._covered(source, layers, frame)).area, .01)
                result = subject.restore(parts, layers, self.field)
                self.assertIsNotNone(result)
                self.assertEqual(set(result), {'roof_0', 'wall_0'})
                self.check_footings(parts, layers, result=result)
                added = unary_union([Polygon(f[:, (0, 2)]) for f in result['roof_0']])
                self.assertLess(source.difference(added).area, .02)
                self.assertGreater(source.area, 100.)
                self.assertLess(added.area, 420.)
                for faces in result.values():
                    a, b, c = faces.transpose(1, 0, 2)
                    self.assertTrue(np.linalg.norm(np.cross(b-a, c-a), axis=1).min() > 0.)

    def check_footings(self, parts, layers, *, result):
        posts = [p for p in parts if p['name'] == subject.POST]
        self.assertEqual(14, len(posts))
        centers = [Polygon(p['outlines'][0]).centroid.coords[0] for p in posts]
        baseline = np.maximum(heights(layers.get('roof_0', subject.EMPTY), np.asarray(centers)),
                              heights(layers['slab_0'], np.asarray(centers)))
        for i, (x, z) in enumerate(centers):
            vertices = result['wall_0'].reshape(-1, 3)
            near = np.linalg.norm(vertices[:, ::2] - [x, z], axis=1) < .4
            self.assertLessEqual(vertices[near, 1].min(), baseline[i])
            top = heights(result['roof_0'], np.array([[x, z]]))[0]
            self.assertGreater(top, baseline[i] + 6.)
            self.assertAlmostEqual(top, vertices[near, 1].max(), delta=.25)

    def test_incomplete_raised_or_already_represented_frame_stays_unchanged(self):
        parts = self.groups['7_6']
        layers = read_mesh((TILES / '7_6.glb').read_bytes())
        self.assertIsNone(subject.restore(parts, {}, self.field))
        self.assertIsNone(subject.restore(parts, layers, FlatField()))
        self.assertIsNone(subject.restore(parts[:-1], layers, self.field))
        output = subject.restore(parts, layers, self.field)
        self.assertIsNone(subject.restore(parts, layers | output, self.field))
        moved = copy.deepcopy(parts)
        next(p for p in moved if p['name'] == subject.POST)['transform'][4] += 1
        self.assertIsNone(subject.restore(moved, layers, self.field))

    def cross_frame_coverage(self, parts, layers, frame):
        feet = subject._feet(parts, layers, frame)
        ribs = subject._ribs(parts, self.field, frame)
        skeleton = subject._skeleton(parts, frame, (feet, ribs))
        pieces = [shape for part in parts if part['name'] == subject.DOCK
                  for shape in subject._pieces(*subject._fragments(part, frame))]
        supports = subject._covered(union_all(pieces), {'roof_0': skeleton.faces('roof_0')}, frame)
        expanded = subject._patches(parts, frame, supports)
        for piece in expanded:
            self.assertTrue(piece.intersection(frame[4]).area > .02 or
                            piece.intersection(supports).area > .02)
        shape = union_all(expanded)
        self.assertLess(shape.difference(union_all(pieces)).area, .001)
        return shape

    def test_uncovered_source_sheets_touch_verified_cross_frames(self):
        cases = {
            '12_13/b/129': [(3271, 3541), (3273, 3543), (3271, 3495)],
            '7_7/b/295': [(1899, 1797), (1901, 1803)],
            '7_7/b/361': [(1963, 1803), (1967, 1805)],
            '7_7/b/608': [(2003, 1967), (2009, 1971)],
        }
        for owner, parts in self.candidates:
            anchor = next(p['key'] for p in parts if p['key'] in subject.ANCHORS)
            if anchor not in cases:
                continue
            frame = subject._frame(parts)
            old = union_all(subject._patches(parts, frame))
            layers = self.layers(owner)
            shape = self.cross_frame_coverage(parts, layers, frame)
            result = subject.restore(parts, layers, self.field)
            self.assertIsNotNone(result)
            for xy in cases.pop(anchor):
                point = Point(xy)
                self.assertFalse(old.covers(point), (anchor, xy))
                self.assertTrue(shape.covers(point), (anchor, xy))
                actual = heights(result['roof_0'], np.array([xy]))[0]
                self.assertAlmostEqual(subject._height(np.array(xy), frame), actual, delta=.03)
            self.assertAlmostEqual(old.area, union_all(subject._patches(parts, frame, Polygon())).area)
        self.assertFalse(cases)

    def test_candidate_adds_to_existing_layers_and_rejects_changed_layouts(self):
        from panels import Candidate, _restore
        parts = self.groups['4_12']
        blob = (TILES / '4_12.glb').read_bytes()
        candidate = Candidate(parts, ('dock_sheet', subject.restore), multiple=True)
        updated, notes, additions = _restore([candidate], blob, field=self.field)
        self.assertEqual([n['kind'] for n in notes], ['dock_sheet'])
        self.assertEqual(len(additions), 2)
        layers = read_mesh(blob)
        for name, triangles in updated.items():
            np.testing.assert_array_equal(triangles[:len(layers[name])], layers[name])
        self.assertFalse(subject.matches('erangel', parts))
        for name, key in ((subject.RAIL, 'transform'), (subject.DOCK, 'origin_height_m')):
            altered = copy.deepcopy(parts)
            part = next(p for p in altered if p['name'] == name)
            if key == 'transform':
                part[key][4] += 2
            else:
                part[key] += 3
            self.assertIsNone(subject.restore(altered, layers, self.field))


if __name__ == '__main__':
    unittest.main()

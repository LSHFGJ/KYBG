import unittest
import json
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
import woodhouse_roofs as w


def roof():
    return dict(name=w.ROOF, key='5_27/b/36', transform=[-.076,-1.187,.977,-.063,1375.,7133.1],
                origin_height_m=6.66, local_bounds_m=[-4.34,-3.95,-.19,3.19,3.97,2.62],
                vertical_bounds_m=[6.47,9.28], sections=[{'segments': [[1371.85,7135.61,1371.85,7135.61]]}])


def floor():
    return dict(name=w.FLOOR, key='5_27/b/34', transform=[-.058,-.904,.904,-.058,1375.74,7133.74], origin_height_m=2.46)


class Field:
    def sample(self, x, z, *, raw=False):
        return np.full(np.shape(x), 9.3 if raw else 2.1)


class RoofTests(unittest.TestCase):
    def test_restores_measured_roof_and_six_open_posts(self):
        result = w.restore([roof(), floor()], {}, Field())
        self.assertIsNotNone(result)
        self.assertEqual(72, len(result['wall_0']))
        self.assertTrue(np.allclose([2.07, 9.28], [result['wall_0'][:,:,1].min(),result['roof_0'][:,:,1].max()], atol=.01))
        self.assertTrue(all(v.dtype == np.dtype('<f4') for v in result.values()))
        for faces in result.values():
            self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0]),axis=1)>0))

    def test_existing_roof_is_clipped_and_low_roof_preserved(self):
        m = w.Mesh(roof())
        p = m.world([(-2.5, 1., -2.), (-1., 1., -2.), (-1., 1., 2.), (-2.5, 1., 2.)])
        existing = np.asarray([p[[0,1,2]],p[[0,2,3]]],dtype='<f4')
        out = w.restore([roof(),floor()], {'roof_0': existing}, Field())
        self.assertIsNotNone(out)
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        old = unary_union([Polygon(t[:,(0,2)]) for t in existing])
        added = unary_union([Polygon(t[:,(0,2)]) for t in out['roof_0']])
        self.assertLess(old.intersection(added).area, .01)
        low = existing.copy(); low[:,:,1] = .8
        uncut = w.restore([roof(),floor()], {'roof_0':low}, Field())
        self.assertEqual(8, len(uncut['roof_0']))

    def test_refuses_obstructions_and_unsupported_floor(self):
        obstruction = np.array([[[1371.8,3,7135.5],[1372.,4,7135.5],[1371.9,5,7135.7]]],dtype='<f4')
        self.assertIsNone(w.restore([roof(),floor()], {'wall_0':obstruction}, Field()))
        f=floor(); f['origin_height_m']=0
        self.assertIsNone(w.restore([roof(),f], {}, Field()))

    def test_collect_refuses_mixed_or_missing_floor(self):
        r=roof(); f=floor()
        records=[r,f]+[dict(name=w.BEAM,key=f'b{i}',transform=[1,0,0,1,1375+i*.01,7133],origin_height_m=4) for i in range(12)]+[dict(name=w.FENCE,key=f'p{i}',transform=[1,0,0,1,1375+i*.01,7133],origin_height_m=1) for i in range(4)]
        raw={'instances': [(p['key'], [str(i), *p['transform'], p['origin_height_m']]) for i,p in enumerate(records)], 'families': [[r['key']]]}
        snap=SimpleNamespace(slug='rondo',jobs={'5_27':raw},models={str(i):{'name':p['name']} for i,p in enumerate(records)})
        with patch.object(w, 'instance_record', side_effect=lambda row, model, key: next(p for p in records if p['key']==key)):
            self.assertEqual(1,len(list(w.collect(snap))))
            raw['families']=[[r['key'], 'another_roof']]
            records.append(dict(r, key='another_roof'))
            raw['instances'].append(('another_roof',raw['instances'][0][1]))
            self.assertEqual([],list(w.collect(snap)))


class OfflineRoofTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tiled_pipeline import packed_map
        from tiled_pipeline.model_blocks import read_slice
        from mesh_io import read_mesh
        root = Path('target/atlas-input/rondo')
        original = Path('target/atlas-glb/rondo/tiles/22_9.glb')
        if not (root / 'prepass.json').is_file() or not original.is_file():
            raise unittest.SkipTest('requires offline Rondo data and original tile')
        data = json.loads((root / 'prepass.json').read_bytes())['data']
        models = {}
        for span in data['models']['blocks'].values():
            models.update(read_slice(root / 'models.pack', span))
        job = next(j for j in data['jobs'] if j['id'] == '22_9')
        cls.job = packed_map.read_job(root, job['span'])
        cls.snap = SimpleNamespace(slug='rondo', jobs={'22_9': cls.job}, models=models)
        cls.field = packed_map.open_field(root, data['field'])
        cls.blob = original.read_bytes()
        cls.layers = read_mesh(cls.blob)

    def test_adds_supported_roof_at_source_beams(self):
        candidates = list(w.collect(self.snap))
        parts = next(p for _, p in candidates if p[0]['key'] == '22_9/b/2')
        self.assertEqual(7, len(parts))
        self.assertEqual({'22_9/b/81', '22_9/b/82', '22_9/b/83', '22_9/b/84'},
                         {p['key'] for p in parts[1:5]})
        self.assertEqual({'22_9/b/71', '22_9/b/72'}, {p['key'] for p in parts[5:]})
        mesh = w.Mesh(parts[0])
        self.assertLess(w._coverage(w._local_layers(self.layers, mesh), mesh).area, 1)
        result = w.restore(parts, self.layers, self.field)
        self.assertIsNotNone(result)
        self.assertEqual({'roof_0', 'wall_0'}, set(result))
        self.assertEqual(72, len(result['wall_0']))
        self.assertAlmostEqual(5.6, result['wall_0'][:, :, 1].min(), delta=.3)
        self.assertAlmostEqual(12.43, result['roof_0'][:, :, 1].max(), places=2)
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        source = unary_union([Polygon(ring) for facet in parts[0]['roof_facets']
                              for ring in facet['outlines']])
        added = unary_union([Polygon(face[:, (0, 2)]) for face in result['roof_0']])
        self.assertLess(source.symmetric_difference(added).area, .03)
        self.assertTrue(w._frame_clear(mesh, w._local_layers(self.layers, mesh)))
        with_added = {**self.layers, **result}
        self.assertIsNone(w.restore(parts, with_added, self.field))
        points = mesh.world([(x, 0, z) for x, z in w.POSTS])
        np.testing.assert_allclose(5.6, self.field.sample(points[:, 0], points[:, 2], raw=False), atol=.3)
        np.testing.assert_allclose(12.43, self.field.sample(points[:, 0], points[:, 2], raw=True), atol=.8)

    def test_refuses_moved_beam_ground_dsm_and_obstruction(self):
        parts = next(p for _, p in w.collect(self.snap) if p[0]['key'] == '22_9/b/2')
        moved = [dict(p) for p in parts]
        moved[1]['transform'] = list(moved[1]['transform'])
        moved[1]['transform'][4] += 2
        self.assertIsNone(w.restore(moved, self.layers, self.field))
        class BadField:
            def sample(self, x, z, *, raw=False):
                return np.full(np.shape(x), 0.)
        self.assertIsNone(w.restore(parts, self.layers, BadField()))
        class ChangedField:
            def __init__(self, changed):
                self.changed = changed
            def sample(self, x, z, *, raw=False):
                if raw == self.changed:
                    return np.zeros(np.shape(x))
                return self_field.sample(x, z, raw=raw)
        self_field = self.field
        for raw in (False, True):
            self.assertIsNone(w.restore(parts, self.layers, ChangedField(raw)))
        point = w.Mesh(parts[0]).world([(0, 0, 0)])[0]
        wall = np.array([[point + [-.2, 0, 0], point + [.2, 0, 0], point + [0, 2, 0]]])
        self.assertIsNone(w.restore(parts, {**self.layers, 'wall_0': wall}, self.field))

    def test_rejects_mixed_family_and_ambiguous_beams(self):
        raw = dict(self.job)
        raw['families'] = [list(f) for f in self.job['families']]
        family = next(f for f in raw['families'] if '22_9/b/2' in f)
        other = next(uid for uid, row in raw['instances']
                     if self.snap.models[row[0]]['name'] == w.BEAM)
        family.append(other)
        snap = SimpleNamespace(slug='rondo', jobs={'22_9': raw}, models=self.snap.models)
        self.assertFalse(any(p[0]['key'] == '22_9/b/2' for _, p in w.collect(snap)))
        parts = next(p for _, p in w.collect(self.snap) if p[0]['key'] == '22_9/b/2')
        duplicate = dict(parts[1], key='duplicate')
        self.assertIsNone(w._frame_parts(parts[0], parts[1:] + [duplicate]))

    def test_panel_pipeline_adds_frame_and_roof_to_original_tile(self):
        from panels import Candidate, _restore
        parts = next(p for _, p in w.collect(self.snap) if p[0]['key'] == '22_9/b/2')
        item = Candidate(parts, ('woodhouse', w.restore), multiple=True)
        updated, notes, additions = _restore([item], self.blob, field=self.field)
        self.assertEqual({'roof_0', 'wall_0'}, set(updated))
        self.assertEqual('22_9/b/2', notes[0]['uid'])
        self.assertEqual(2, len(additions))
        self.assertEqual(np.dtype('<f4'), updated['roof_0'].dtype)

    def test_existing_roof_gets_support_without_duplicate_roof(self):
        parts = next(p for _, p in w.collect(self.snap) if p[0]['key'] == '22_9/b/2')
        roof = w.restore(parts, self.layers, self.field)['roof_0']
        current = {**self.layers, 'roof_0': np.concatenate((self.layers['roof_0'], roof))}
        result = w.restore(parts, current, self.field)
        self.assertIsNotNone(result)
        self.assertEqual({'wall_0'}, set(result))
        self.assertEqual(72, len(result['wall_0']))
        from shapely.geometry import MultiPoint, Point
        faces = result['wall_0']
        for i, post in enumerate(parts[1:5]):
            column = faces[i*12:(i+1)*12]
            crossbar = faces[(4+i%2)*12:(5+i%2)*12]
            post_plan = MultiPoint(column[:, :, (0, 2)].reshape(-1, 2)).convex_hull
            bar_plan = MultiPoint(crossbar[:, :, (0, 2)].reshape(-1, 2)).convex_hull
            self.assertTrue(post_plan.covers(Point(post['transform'][4:])))
            self.assertGreater(post_plan.intersection(bar_plan).area, 0)
            self.assertGreaterEqual(crossbar[:, :, 1].max(), column[:, :, 1].max())
            ground = self.field.sample(*post['transform'][4:], raw=False)
            self.assertAlmostEqual(ground - .03, column[:, :, 1].min(), delta=.01)
        mesh = w.Mesh(parts[0])
        inverse = np.linalg.inv(mesh.basis[np.ix_([0, 2], [0, 2])])
        for i, beam in enumerate(parts[5:]):
            offset = (np.asarray(beam['transform'][4:]) - mesh.origin[(0, 2),]) @ inverse
            eaves = mesh.world([(-2.95, 0, offset[1]), (1.79, 0, offset[1])])
            bar = faces[(4+i)*12:(5+i)*12]
            shape = MultiPoint(bar[:, :, (0, 2)].reshape(-1, 2)).convex_hull
            self.assertTrue(all(shape.covers(Point(p[(0, 2),])) for p in eaves))
            self.assertLessEqual(bar[:, :, 1].min(), mesh.origin[1] - .08)
            self.assertGreaterEqual(bar[:, :, 1].max(), mesh.origin[1] - .08)
        self.assertIsNone(w.restore(parts, {**current, **result}, self.field))

    def test_rejects_missing_crossbeam_and_post_collision(self):
        parts = next(p for _, p in w.collect(self.snap) if p[0]['key'] == '22_9/b/2')
        self.assertIsNone(w.restore(parts[:-1], self.layers, self.field))
        moved = [dict(p) for p in parts]
        moved[5]['transform'] = list(moved[5]['transform'])
        moved[5]['transform'][4] += 2
        self.assertIsNone(w.restore(moved, self.layers, self.field))
        x, z = parts[1]['transform'][4:]
        wall = np.array([[[x, 6, z], [x, 9, z], [x, 6, z + .05]]])
        self.assertIsNone(w.restore(parts, {'wall_0': wall}, self.field))
        for index, value in [(1, [0]), (5, [float('nan')]*6)]:
            invalid = [dict(p) for p in parts]
            invalid[index]['transform'] = value
            self.assertIsNone(w.restore(invalid, self.layers, self.field))

    def test_old_woodhouse_family_still_restores_original_tile(self):
        from tiled_pipeline import packed_map
        from mesh_io import read_mesh
        root = Path('target/atlas-input/rondo')
        tile = Path('target/atlas-glb/rondo/tiles/5_27.glb')
        if not tile.is_file():
            self.skipTest('requires original 5_27 tile')
        data = json.loads((root / 'prepass.json').read_bytes())['data']
        job = next(j for j in data['jobs'] if j['id'] == '5_27')
        raw = packed_map.read_job(root, job['span'])
        snap = SimpleNamespace(slug='rondo', jobs={'5_27': raw}, models=self.snap.models)
        groups = [p for _, p in w.collect(snap) if len(p) == 2]
        self.assertEqual(3, len(groups))
        layers = read_mesh(tile.read_bytes())
        for parts in groups:
            result = w.restore(parts, layers, self.field)
            self.assertIsNotNone(result)
            self.assertEqual(72, len(result['wall_0']))

if __name__ == '__main__': unittest.main()

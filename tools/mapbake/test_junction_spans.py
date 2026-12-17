import unittest
import numpy as np
import junction_spans as spans


def parts():
    return [dict(name=n, transform=list(t), origin_height_m=h, local_bounds_m=list(b))
            for n,t,h,b in spans.EXPECTED]


class Field:
    def sample(self, east, south, *, raw=False):
        d = np.dot(np.array([east, south])-spans.ORIGIN, spans.AXIS)
        ground = np.interp(d, [-40, -16, 0, 16, 40], [2.1, 2.07, 1.88, 2.45, 2.7])
        return (6.4 if abs(d) < 13 else 2.5) if raw else ground


class JunctionTest(unittest.TestCase):
    def test_exact_family_and_exceptions(self):
        sample = parts()
        self.assertTrue(spans.matches('rondo', sample))
        self.assertFalse(spans.matches('taego', sample))
        self.assertFalse(spans.matches('rondo', sample[:-1]))
        self.assertFalse(spans.matches('rondo', sample + [sample[0]]))
        moved = parts(); moved[3]['transform'][4] += .1
        self.assertFalse(spans.matches('rondo', moved))

    def test_open_deck_and_rebuilt_props(self):
        out = spans.build(parts(), {'wall_0': np.ones((1, 3, 3))}, Field())
        self.assertIsNotNone(out)
        self.assertTrue({'deck_0', 'wall_0', 'roof_0'} <= out.keys())
        for faces in out.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.isfinite(faces).all())
            self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                     faces[:, 2]-faces[:, 0]), axis=1) > 1e-6).all())
        deck = out['deck_0']
        stations = (deck[:, :, [0, 2]]-spans.ORIGIN) @ spans.AXIS
        for station in (-40, 40):
            ys = deck[:, :, 1][abs(stations-station) < .02]
            point = spans.ORIGIN + station*spans.AXIS
            self.assertAlmostEqual(Field().sample(*point), ys.max(), delta=.01)
        self.assertLess(out['wall_0'][:,:,1].max(), 5.)
        self.assertIsNone(spans.build(parts(), {}, Field()))
        bad = parts(); bad[0]['origin_height_m'] += 1
        self.assertIsNone(spans.build(bad, {'wall_0': np.ones((1, 3, 3))}, Field()))

    def test_rejects_invalid_terrain(self):
        class Buried:
            def sample(self, east, south, *, raw=False): return 8.
        self.assertIsNone(spans.build(parts(), {'wall_0': np.ones((1, 3, 3))}, Buried()))

    def test_both_deck_triangles_face_up_and_continuously_join(self):
        mesh = spans.Mesh({'transform': [*spans.SIDE, *spans.AXIS, *spans.ORIGIN],
                           'origin_height_m': 0.})
        levels = spans._levels(Field())
        spans._deck(mesh, levels)
        faces = mesh.faces('deck_0')
        normals = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
        upward = normals[:, 1] > 0
        expected = 2 * (len(spans.OFFSETS)-1) * (len(spans.STATIONS)-1)
        self.assertEqual(expected, upward.sum())
        # Each quad has two distinct upward triangles sharing its diagonal.
        top = faces[upward].reshape(-1, 2, 3, 3)
        np.testing.assert_array_equal(top[:, 0, 0], top[:, 1, 0])
        np.testing.assert_array_equal(top[:, 0, 2], top[:, 1, 1])
        self.assertTrue((np.cross(top[:, :, 1]-top[:, :, 0],
                                  top[:, :, 2]-top[:, :, 0])[:, :, 1] > 0).all())

    def test_rejects_wrong_deck_dsm(self):
        class Changed(Field):
            def sample(self, east, south, *, raw=False):
                return 9. if raw else super().sample(east, south)
        self.assertIsNone(spans.build(parts(), {'wall_0': np.ones((1, 3, 3))}, Changed()))


class OfflineJunctionTest(unittest.TestCase):
    def test_real_family_and_banks(self):
        import json
        from pathlib import Path
        from engine.normalize import instance_record
        from tiled_pipeline import packed_map

        root = Path('target/atlas-input/rondo')
        if not (root/'prepass.json').exists():
            self.skipTest('offline Rondo source missing')
        data = json.loads((root/'prepass.json').read_bytes())['data']

        def read(name, span):
            with (root/name).open('rb') as stream:
                stream.seek(span[0])
                return json.loads(stream.read(span[1]))

        models = {}
        for span in data['models']['blocks'].values():
            models.update(read('models.pack', span))
        span = next(j['span'] for j in data['jobs'] if j['id'] == '25_13')
        job = read('jobs.pack', span)
        rows = dict(job['instances'])
        def family(uid):
            ids = next(f for f in job['families'] if uid in f)
            return [instance_record(rows[u], models[rows[u][0]], key=u) for u in ids]
        group = family('25_13/b/244')
        self.assertTrue(spans.matches('rondo', group))
        self.assertFalse(spans.matches('rondo', family('25_13/b/139')))
        self.assertFalse(spans.matches('rondo', family('25_13/b/138')))
        field = packed_map.open_field(root, data['field'])
        result = spans.build(group, {'wall_0': np.ones((1, 3, 3))}, field)
        self.assertIsNotNone(result)
        faces = result['deck_0']
        normals = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
        top = normals[normals[:, 1] > 0]
        slope = np.linalg.norm(top[:, [0, 2]], axis=1) / top[:, 1]
        self.assertLess(slope.max(), .11)
        self.assertEqual(60, len(result['wall_0']))
        self.assertEqual(16, len(result['roof_0']))
        levels = spans._levels(field)
        for i in (0, -1):
            for j, offset in enumerate(spans.OFFSETS):
                point = spans.ORIGIN + spans.STATIONS[i]*spans.AXIS + offset*spans.SIDE
                self.assertAlmostEqual(field.sample(*point), levels[i, j], delta=.001)
        village = np.array([6516.47, 3560.65])
        axis = np.array([-.259, .966]); axis /= np.linalg.norm(axis)
        village_entry = village - 20*axis
        bridge_entry = spans.ORIGIN - 40*spans.AXIS
        self.assertGreater(np.linalg.norm(village_entry - bridge_entry), 14.)


def _route_sources():
    import json
    from pathlib import Path
    from collections import Counter
    from engine.normalize import instance_record
    from engine.site_parts import build_yards
    from tiled_pipeline import packed_map
    from mesh_io import read_mesh

    root = Path('target/atlas-input/rondo')
    glb = Path('target/atlas-glb/rondo/tiles/25_13.glb')
    if not (root/'prepass.json').is_file() or not glb.is_file():
        raise unittest.SkipTest('offline Rondo source or current tile missing')
    data = json.loads((root/'prepass.json').read_bytes())['data']
    def read(name, span):
        with (root/name).open('rb') as stream:
            stream.seek(span[0])
            return json.loads(stream.read(span[1]))
    models = {}
    for span in data['models']['blocks'].values():
        models.update(read('models.pack', span))
    span = next(x['span'] for x in data['jobs'] if x['id'] == '25_13')
    rows = dict(read('jobs.pack', span)['instances'])
    numbers = [188, 189, 190, *range(259, 265), *range(1769, 1775)]
    records = [instance_record(rows[uid], models[rows[uid][0]], key=uid)
               for uid in (f'25_13/p/{x}' for x in numbers)]
    field = packed_map.open_field(root, data['field'])
    nodes = []
    build_yards(records, field.sample, nodes=nodes, tallies=Counter())
    current = {tri.tobytes() for tri in read_mesh(glb.read_bytes())['yard_0']}
    return nodes, current


def _yard_footprint(node, current):
    from shapely.geometry import Polygon
    from shapely import union_all
    mesh = node['mesh']
    faces = np.asarray(mesh.positions, dtype='<f4')[mesh.indices].reshape(-1, 3, 3)
    if not all(tri.tobytes() in current for tri in faces):
        raise AssertionError('source does not match current GLB')
    polygons = [Polygon(tri[:, [0, 2]]) for tri in faces]
    return union_all([p for p in polygons if p.area > 1e-5])


def _route_point(station, offset):
    return spans.ORIGIN + station*spans.AXIS + offset*spans.SIDE


class RouteSourceTest(unittest.TestCase):
    def test_obstacles_and_clear_corridor_from_current_tile(self):
        from shapely.geometry import LineString, Polygon
        nodes, current = _route_sources()
        self.assertEqual(15, len(nodes))
        shapes = {node['audit']['source']: _yard_footprint(node, current) for node in nodes}
        line = lambda offset: LineString([_route_point(-40, offset), _route_point(40, offset)])
        self.assertFalse(any(shape.intersects(line(-2)) for shape in shapes.values()))
        self.assertTrue(shapes['25_13/p/189'].intersects(line(0)))  # shrub
        self.assertTrue(shapes['25_13/p/264'].intersects(line(2)))  # steel fence
        self.assertTrue(shapes['25_13/p/263'].intersects(line(2)))
        strip = Polygon([_route_point(-40, -3.1), _route_point(40, -3.1),
                         _route_point(40, -.6), _route_point(-40, -.6)])
        self.assertFalse(any(shape.intersects(strip) for shape in shapes.values()))
        output = spans.build(parts(), {'wall_0': np.ones((1, 3, 3))}, Field())
        for tri in output['roof_0']:
            self.assertFalse(Polygon(tri[:, [0, 2]]).intersects(strip))


if __name__ == '__main__':
    unittest.main()

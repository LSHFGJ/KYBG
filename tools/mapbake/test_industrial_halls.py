import json
import unittest
from collections import Counter
from pathlib import Path

import numpy as np
from engine import grouping, walls
from shapely.geometry import LineString, Point, Polygon
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key
from rebuild import _faces
from buildings import rebuild_hall
from forms import Mesh
from industrial_halls import LARGE, SMALL, _layers, build, matches, split_parts

ROOT = Path('target/atlas-input/erangel')


def sample(tile, number):
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    field = packed_map.open_field(ROOT, data['field'])
    span = next(j['span'] for j in data['jobs'] if j['id'] == tile)
    raw = packed_map.read_job(ROOT, span)
    uid = f'{tile}/b/{number}'
    family = next(f for f in raw['families'] if uid in f)
    rows = [r for r in raw['instances'] if r[0] in set(family)]
    needed = {r[1][0] for r in rows}
    models = {}
    for block in data['models']['blocks'].values():
        models.update({k: v for k, v in read_slice(ROOT / 'models.pack', block).items() if k in needed})
    raw = {**raw, 'families': [family], 'instances': rows, 'rock_outlines': []}
    scene = architecture.realize(raw, models, bounds(parse_key(tile), field.origin))
    body = architecture.geometry(scene, field)
    group, = body['groups']
    old = _faces([n for n in body['nodes'] if n['group'] == group['id']], ([group], field))
    return group, old, field


def full_sample(tile, number):
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    field = packed_map.open_field(ROOT, data['field'])
    raw = packed_map.read_job(ROOT, next(j['span'] for j in data['jobs'] if j['id'] == tile))
    needed = {row[0] for _, row in raw['instances']}
    models = {}
    for block in data['models']['blocks'].values():
        models.update({k: v for k, v in read_slice(ROOT / 'models.pack', block).items() if k in needed})
    scene = architecture.realize(raw, models, bounds(parse_key(tile), field.origin))
    body = architecture.geometry(scene, field)
    group = next(g for g in body['groups'] if f'{tile}/b/{number}' in g['keys'])
    nodes = [n for n in body['nodes'] if n['group'] == group['id']]
    old = _faces(nodes, ([group], field))
    source_nodes = [n for n in nodes if n.get('audit', {}).get('source')]
    return group, old, field, _faces(source_nodes, ([group], field))


@unittest.skipUnless(ROOT.exists(), 'offline Erangel sample unavailable')
class IndustrialHallsTests(unittest.TestCase):
    def test_full_tiles_keep_source_nodes(self):
        for tile, number in [('23_19', 237), ('28_17', 1253)]:
            with self.subTest(tile=tile):
                group, old, field, sources = full_sample(tile, number)
                self.assertGreater(len(group['fixtures']), 200)
                self.assertGreaterEqual(len(group['details']), 28)
                self.assertFalse(group['doors'])
                new = build(group['parts'], old, field, group=group)
                self.assertIsNotNone(new)
                self.assertNotIn('slab_1', new)
                self.check_entries(group, new)
                for layer, faces in sources.items():
                    have = Counter(t.tobytes() for t in new[layer])
                    need = Counter(t.tobytes() for t in faces)
                    self.assertFalse(need - have, f'{tile}: lost source faces in {layer}')
                extra = np.array([[[6000, 3, 4000], [6001, 3, 4000], [6000, 4, 4000]]], dtype='<f4')
                extended = {**old, 'wall_0': np.concatenate((old['wall_0'], extra))}
                retained = build(group['parts'], extended, field, group=group)
                self.assertTrue(any(np.array_equal(extra[0], t) for t in retained['wall_0']))
                self.assertIsNone(build(group['parts'], old, field, group={**group, 'doors': [{}]}))

    def check_entries(self, group, replacement):
        walls_world = np.concatenate([v for k, v in replacement.items() if k.startswith('wall_')])
        checked = 0
        for parts, name in zip(split_parts(group['parts']), (SMALL, LARGE)):
            mesh = Mesh(next(p for p in parts if p['name'] == name))
            inverse = np.linalg.inv(mesh.basis)
            walls = (walls_world - mesh.origin) @ inverse
            segments = section_segments(walls, height=2)
            for part in group['fixtures']:
                if part['name'] != 'SM_Baltic_Door_Frame_01':
                    continue
                pos = np.array([part['transform'][4], part['origin_height_m'], part['transform'][5]])
                x, y, z = (pos - mesh.origin) @ inverse
                if not (-17 < x < 17 and -10 < z < 10 and y < 1):
                    continue
                direction = np.array([.8, 0]) if abs(x) > 1.5 * abs(z) else np.array([0, .8])
                point = np.array([x, z])
                ray = LineString([point - direction, point + direction])
                self.assertFalse(any(segment.intersects(ray) for segment in segments), part['key'])
                checked += 1
        self.assertEqual(10, checked)

    def test_two_samples_and_exception(self):
        for tile, number in [('23_19', 237), ('28_17', 1253)]:
            with self.subTest(tile=tile):
                group, old, field = sample(tile, number)
                parts = group['parts']
                minimal = [{'name': p['name'], 'transform': p['transform']} for p in parts]
                self.assertTrue(matches('erangel', minimal))
                self.assertFalse(matches('miramar', minimal))
                self.assertFalse(matches('erangel', minimal + [dict(name='unknown', transform=[1, 0, 0, 1, 0, 0])]))
                first, second = split_parts(parts)
                self.assertEqual((86, 64), (len(first), len(second)))
                new = build(parts, old, field, group=group)
                self.assertIsNotNone(new)
                self.check_platform(second, field, replacement=new)
                self.check_door(first)
                self.check_roofs(first, second, replacement=new)
                self.check_eaves(first, second, replacement=new)
                self.assertTrue(any(k.startswith('roof_') for k in new))
                self.assertGreater(len(old['slab_1']), 600)
                self.assertFalse(any(k == 'slab_1' for k in new))
                self.assertTrue(any(k.startswith('slab_') for k in new))
                for faces in new.values():
                    self.assertEqual((3, 3), faces.shape[1:])
                    self.assertEqual(np.dtype('<f4'), faces.dtype)
                    self.assertTrue(np.isfinite(faces).all())
                    self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 1e-6).all())
                self.assertLessEqual(max(float(x[:,:,1].max()) for x in new.values()), max(float(x[:,:,1].max()) for x in old.values()) + .05)
                altered = dict(group, details=[{'name': 'unknown'}])
                self.assertIsNone(build(parts, old, field, group=altered))
        group, _, _ = sample('23_23', 1376)
        self.assertFalse(matches('erangel', group['parts']))

    def check_platform(self, parts, field, *, replacement):
        group = grouping.group_record(0, parts)
        group.update(doors=[], fixtures=[], details=[], storeys=[])
        nodes = []
        walls.describe_group(group, [], nodes=nodes, tallies=Counter(), terrain_height=field.sample)
        separate = _layers(nodes, group, field)
        for layer, faces in separate.items():
            if layer.startswith('slab_'):
                actual = {tuple(row.reshape(-1)) for row in replacement[layer]}
                expected = {tuple(row.reshape(-1)) for row in faces}
                self.assertTrue(expected <= actual, f'platform source faces missing in {layer}')

    def check_door(self, parts):
        part = next(p for p in parts if p['name'] == SMALL)
        mesh = Mesh(part)
        rebuild_hall(part, mesh)
        faces = mesh.faces('wall_0')
        local = (faces - mesh.origin) @ np.linalg.inv(mesh.basis)
        end = part['local_bounds_m'][0] + .4 + .14
        vertical = local[np.max(np.abs(local[:, :, 0] - end), axis=1) < .02]
        def covers(height, depth):
            point = Point(height, depth)
            return any(Polygon(t[:, 1:]).buffer(.001).covers(point) for t in vertical)
        self.assertFalse(covers(2, 0))
        self.assertTrue(covers(5.5, 0))

    def check_roofs(self, first, second, *, replacement):
        roof = replacement['roof_0']
        for parts, name, top in ((first, SMALL, 11.09), (second, LARGE, 10.02)):
            part = next(p for p in parts if p['name'] == name)
            mesh = Mesh(part)
            local = (roof - mesh.origin) @ np.linalg.inv(mesh.basis)
            mid = local.mean(axis=1)
            selected = local[(abs(mid[:, 0]) < 16.5) & (abs(mid[:, 2]) < 10)]
            self.assertGreater(len(selected), 2)
            heights = selected[:, :, 1]
            self.assertAlmostEqual(top, float(heights.max()), delta=.06)
            self.assertGreater(float(np.ptp(heights)), 1.5)

    def check_eaves(self, first, second, *, replacement):
        walls_world = np.concatenate([v.reshape(-1, 3) for k, v in replacement.items()
                                      if k.startswith('wall_')])
        cases = ((first, SMALL, (-9.75, 9.75)), (second, LARGE, (-8.1, 7.72)))
        for parts, name, sides in cases:
            part = next(p for p in parts if p['name'] == name)
            mesh = Mesh(part)
            inverse = np.linalg.inv(mesh.basis)
            roof = (replacement['roof_0'] - mesh.origin) @ inverse
            wall = (walls_world - mesh.origin) @ inverse
            for side in sides:
                self.assert_eave(roof, wall, side=side)

    def assert_eave(self, roof, wall, *, side):
        for x in (-10, 10):
            low, height = roof_height(roof, x, side)
            self.assertGreaterEqual(height - low, .055)
            vertices = wall[(abs(wall[:, 0] - x) < 1) &
                            (abs(wall[:, 2] - side) < .4) & (wall[:, 1] > 5)]
            self.assertGreater(len(vertices), 0)
            wall_top = float(vertices[:, 1].max())
            self.assertAlmostEqual(height, wall_top, delta=.06)
            self.assertLessEqual(low, wall_top + .01)


def roof_height(triangles, x, z):
    heights = []
    for triangle in triangles:
        matrix = np.array([triangle[:, 0], triangle[:, 2], [1, 1, 1]])
        if abs(np.linalg.det(matrix)) < 1e-8:
            continue
        weights = np.linalg.solve(matrix, [x, z, 1])
        if min(weights) >= -1e-5:
            heights.append(float(weights @ triangle[:, 1]))
    if not heights:
        raise AssertionError('roof does not cover wall')
    return min(heights), max(heights)


def section_segments(triangles, *, height):
    segments = []
    for tri in triangles:
        points = []
        for i in range(3):
            a, b = tri[i - 1], tri[i]
            if (a[1] <= height < b[1]) or (b[1] <= height < a[1]):
                point = a + (b - a) * ((height - a[1]) / (b[1] - a[1]))
                points.append(point[[0, 2]])
        if len(points) == 2:
            segments.append(LineString(points))
    return segments


if __name__ == '__main__':
    unittest.main()

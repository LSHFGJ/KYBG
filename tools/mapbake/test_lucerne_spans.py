import json
from functools import lru_cache
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline import architecture
from tiled_pipeline.resources import bounds, parse_key
from tiled_pipeline.terrain_grid import Field

import lucerne_spans as lucerne
from mesh_io import read_mesh
from rebuild import _faces

ROOT = Path('target/atlas-input/vikendi')
GROUPS = {'south': ('22_27/b/240', '22_27/b/239'),
          'north': ('22_27/b/238', '22_27/b/248', '22_27/b/246', '22_27/b/237'),
          'west': ('22_26/b/93', '22_26/b/94'), 'short': ('22_26/b/95',)}


def _read(path, span):
    with path.open('rb') as stream:
        stream.seek(span[0])
        return json.loads(stream.read(span[1]))


def _actual():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = {}
    for span in data['models']['blocks'].values():
        models.update(_read(ROOT / 'models.pack', span))
    grid = data['field']
    field = Field(np.load(ROOT / 'heights.npy', mmap_mode='r'),
                  np.load(ROOT / 'surface.npy', mmap_mode='r'), grid['origin'], grid['step'])
    result, raws = {}, {}
    for tile in ('22_27', '22_26'):
        span = next(j['span'] for j in data['jobs'] if j['id'] == tile)
        raw = raws[tile] = _read(ROOT / 'jobs.pack', span)
        realized = architecture.realize(raw, models, bounds(parse_key(tile), grid['origin']))
        body = architecture.geometry(realized, field)
        for label, uids in GROUPS.items():
            for uid in (u for u in uids if u.startswith(tile)):
                group = next(g for g in body['groups'] if any(p['key'] == uid for p in g['parts']))
                nodes = [n for n in body['nodes'] if n['group'] == group['id']]
                result.setdefault(label, []).append((group['parts'], _faces(nodes, ([group], field))))
    return result, field, raws, models


def _bilinear(values, east, south):
    x, y = (east - 1) / 2, (south - 1) / 2
    i, j = int(x), int(y)
    u, v = x - i, y - j
    return float((1-v)*((1-u)*values[j, i]+u*values[j, i+1])
                 + v*((1-u)*values[j+1, i]+u*values[j+1, i+1]))


def _intersections(faces, axis, height):
    xyz = faces.astype(float)
    side = (xyz[:, :, [0, 2]] - axis.origin) @ axis.side
    yz = np.stack((side, xyz[:, :, 1] - height), axis=-1)
    edge1, edge2 = yz[:, 1] - yz[:, 0], yz[:, 2] - yz[:, 0]
    det = edge1[:, 0]*edge2[:, 1] - edge1[:, 1]*edge2[:, 0]
    valid = np.abs(det) > 1e-8
    a, b = edge1[valid], edge2[valid]
    target = -yz[valid, 0]
    denominator = det[valid]
    u = (target[:, 0]*b[:, 1] - target[:, 1]*b[:, 0]) / denominator
    v = (a[:, 0]*target[:, 1] - a[:, 1]*target[:, 0]) / denominator
    return (u >= 0) & (v >= 0) & (u+v <= 1)


def _deck_height(faces, axis, station, *, side=0.):
    triangles = faces.reshape(-1, 12, 3, 3)[:, 2:4].reshape(-1, 3, 3)
    xy = triangles[:, :, [0, 2]] - axis.origin
    xy = np.stack((xy @ axis.direction, xy @ axis.side), axis=-1)
    for tri, points in zip(triangles, xy):
        if station < points[:, 0].min()-.001 or station > points[:, 0].max()+.001:
            continue
        matrix = np.stack((points[1]-points[0], points[2]-points[0]), axis=1)
        if abs(np.linalg.det(matrix)) < 1e-8:
            continue
        u, v = np.linalg.solve(matrix, np.array([station, side]) - points[0])
        if u >= -.002 and v >= -.002 and u+v <= 1.002:
            return float(tri[0, 1] + u*(tri[1, 1]-tri[0, 1]) + v*(tri[2, 1]-tri[0, 1]))
    return None


def _mesh_height(mesh, point):
    xy = mesh[:, :, [0, 2]].astype(float)
    nearby = ((xy.min(1) <= point) & (xy.max(1) >= point)).all(1)
    tri, xy = mesh[nearby], xy[nearby]
    u, v, q = xy[:, 1]-xy[:, 0], xy[:, 2]-xy[:, 0], point-xy[:, 0]
    det = u[:, 0]*v[:, 1] - u[:, 1]*v[:, 0]
    keep = abs(det) > 1e-8
    tri, u, v, q, det = tri[keep], u[keep], v[keep], q[keep], det[keep]
    a = (q[:, 0]*v[:, 1]-q[:, 1]*v[:, 0])/det
    b = (u[:, 0]*q[:, 1]-u[:, 1]*q[:, 0])/det
    hit = (a >= -1e-5) & (b >= -1e-5) & (a+b <= 1+1e-5)
    heights = tri[:, 0, 1] + a*(tri[:, 1, 1]-tri[:, 0, 1]) + b*(tri[:, 2, 1]-tri[:, 0, 1])
    return float(max(heights[hit])) if hit.any() else None


@lru_cache(maxsize=4)
def _tile(tile):
    path = Path('target/atlas-glb/vikendi/tiles') / tile
    return read_mesh(path.read_bytes())


def _source(point, layer):
    tile = f'{int(point[0]//256)}_{int(point[1]//256)}.glb'
    return _mesh_height(_tile(tile)[layer], point)


@unittest.skipUnless((ROOT / 'prepass.json').exists(), 'offline source missing')
class LucerneSpansTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups, cls.field, cls.raws, cls.models = _actual()

    def _check_supports(self, axis, parts, *, faces):
        xy = faces[:, :, [0, 2]] - axis.origin
        station, side = xy @ axis.direction, xy @ axis.side
        for part in parts:
            index = lucerne._position(part, axis)
            at = axis.stations[index]
            for offset in (-lucerne.POST_OFFSET, lucerne.POST_OFFSET):
                chosen = (np.abs(station-at).max(axis=1) < .155)
                chosen &= (np.abs(side-offset).max(axis=1) < .155)
                self.assertGreaterEqual(int(chosen.sum()), 24)
                x, y = axis.origin + at*axis.direction + offset*axis.side
                expected = max(axis.pivot, _bilinear(self.field.heights, x, y))
                heights = faces[chosen, :, 1]
                self.assertAlmostEqual(expected, float(heights.min()), delta=.01)
                self.assertAlmostEqual(axis.pivot+lucerne.EAVE+.02, float(heights.max()), delta=.01)
                self.assertLess(float(heights.min()), axis.height(at)-lucerne.DECK_DEPTH)
                self.assertGreater(float(heights.max()), axis.pivot+lucerne.EAVE)

    def _check_intervals(self, intervals, axis):
        intervals.sort()
        self.assertAlmostEqual(axis.ends[0], intervals[0][0], delta=.02)
        self.assertAlmostEqual(axis.ends[1], intervals[-1][1], delta=.02)
        previous = intervals[0]
        for current in intervals[1:]:
            if np.allclose(previous, current, atol=.002, rtol=0):
                continue
            self.assertAlmostEqual(previous[1], current[0], delta=.002)
            previous = current

    def test_matching_requires_complete_reviewed_groups(self):
        for groups in self.groups.values():
            for parts, _ in groups:
                minimal = [{'name': p['name'], 'transform': p['transform']} for p in parts]
                self.assertTrue(lucerne.matches('vikendi', minimal))
                self.assertFalse(lucerne.matches('erangel', minimal))
                self.assertFalse(lucerne.matches('vikendi', minimal + [minimal[0]]))
                moved = [dict(p) for p in minimal]
                moved[0]['transform'] = list(moved[0]['transform'])
                moved[0]['transform'][0] += .1
                self.assertFalse(lucerne.matches('vikendi', moved))
                self.assertFalse(lucerne.matches('vikendi', minimal + [dict(minimal[0], name='unrelated')]))
                if len(minimal) > 1:
                    self.assertFalse(lucerne.matches('vikendi', minimal[:-1]))

    def test_complete_axes_have_joined_open_and_supported_decks(self):
        for label, groups in self.groups.items():
            axis = lucerne.AXES[label]
            intervals, decks = [], []
            for parts, old in groups:
                self.assertGreater(np.ptp(old['wall_0'][:, :, 1]), 16)
                self.assertTrue(_intersections(old['wall_0'], axis, axis.pivot+11).any())
                output = lucerne.build(parts, old, self.field)
                self.assertEqual({'deck_0', 'roof_0', 'wall_0'}, set(output))
                decks.append(output['deck_0'])
                self._check_supports(axis, parts, faces=output['wall_0'])
                self.assertFalse(_intersections(output['wall_0'], axis, axis.pivot+11).any())
                self.assertGreater(float(output['roof_0'][:, :, 1].min()
                                         - output['deck_0'][:, :, 1].max()), 2.)
                high = max(lucerne.BOUNDS[p['name']][5] for p in parts)
                self.assertAlmostEqual(float(output['roof_0'][:, :, 1].max()), axis.pivot+high, delta=.01)
                for part in parts:
                    # On both variants the ridge at the pivot has the same height.
                    y = _mesh_height(output['roof_0'], np.array(part['transform'][4:]) + .08 * axis.side)
                    self.assertAlmostEqual(y, axis.pivot+16.16, delta=.02)
                for faces in output.values():
                    self.assertEqual(np.dtype('<f4'), faces.dtype)
                    self.assertTrue(np.isfinite(faces).all())
                    area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                   faces[:, 2]-faces[:, 0]), axis=1)
                    self.assertTrue(np.all(area > 1e-5))
                for deck in output['deck_0'].reshape(-1, 12, 3, 3):
                    xyz = deck.reshape(-1, 3)
                    t = (xyz[:, [0, 2]] - axis.origin) @ axis.direction
                    intervals.append((float(t.min()), float(t.max())))
                self.assertLess(float(output['wall_0'][:, :, 1].min()),
                                float(output['deck_0'][:, :, 1].min())-.3)
                self.assertGreaterEqual(float(output['wall_0'][:, :, 1].max()),
                                        float(output['roof_0'][:, :, 1].min())-.01)
            self._check_intervals(intervals, axis)
            all_decks = np.concatenate(decks)
            for t in np.linspace(intervals[0][0]+.1, intervals[-1][1]-.1, 201):
                height = _deck_height(all_decks, axis, t)
                self.assertIsNotNone(height, f'{label}: missing deck at {t}')
                if axis.ends[0]+4.1 < t < axis.ends[1]-4.1:
                    self.assertAlmostEqual(axis.height(t), height, delta=.002)

    def test_three_approach_anchors_and_baked_ground(self):
        for label in GROUPS:
            axis = lucerne.AXES[label]
            for station, expected in axis.anchors:
                x, y = axis.origin + station*axis.direction
                raw = _bilinear(self.field.surface, x, y)
                ground = _bilinear(self.field.heights, x, y)
                self.assertAlmostEqual(expected, raw, delta=.15, msg=label)
                self.assertAlmostEqual(expected, ground, delta=.15, msg=label)
        path = Path('target/atlas-glb/vikendi/tiles/22_27.glb')
        ground = read_mesh(path.read_bytes())['Ground']
        axis = lucerne.AXES['south']
        center = axis.origin + 40*axis.direction
        points = ground[:, :, [0, 2]]
        near = (points.min(axis=1) <= center).all(axis=1) & (points.max(axis=1) >= center).all(axis=1)
        self.assertGreater(int(near.sum()), 0)
        self.assertLess(float(np.abs(ground[near, :, 1] - 34.9).max()), .05)

    def test_ground_and_existing_stair_access(self):
        contacts = {'south': ((-8.7, 'ground', 41.66), (87.82, 'stair', 41.59)),
                    'north': ((-8.7, 'ground', 41.03), (88.6008, 'ground', 41.05)),
                    'west': ((-7.93, 'stair', 37.89), (55.96, 'stair', 37.89)),
                    'short': ((-8., 'ground', 42.39), (23.906, 'ground', 42.54))}
        for label, entries in contacts.items():
            axis = lucerne.AXES[label]
            faces = np.concatenate([lucerne.build(parts, old, self.field)['deck_0']
                                    for parts, old in self.groups[label]])
            for station, kind, expected in entries:
                point = axis.origin + station*axis.direction
                height = _deck_height(faces, axis, station)
                self.assertIsNotNone(height, (label, station))
                self.assertAlmostEqual(expected, height, delta=.08, msg=label)
                direction = -1 if station == entries[0][0] else 1
                sample = point if kind == 'ground' else point + direction*.02*axis.direction
                original = _source(sample, 'Ground' if kind == 'ground' else 'stair_0')
                self.assertAlmostEqual(expected, original, delta=.08, msg=label)
                if kind == 'ground':
                    self._check_ground_contact(axis, faces, station=station, direction=direction)
                else:
                    self._check_stairs(axis, faces, station=station, direction=direction)

    def _check_stairs(self, axis, faces, *, station, direction):
        for side in (-1., 0., 1.):
            outside = station+direction*.03
            point = axis.origin+outside*axis.direction+side*axis.side
            stair = _source(point, 'stair_0')
            deck = _deck_height(faces, axis, station, side=side)
            self.assertIsNotNone(stair)
            self.assertAlmostEqual(stair, deck, delta=.08)
            self.assertIsNone(_deck_height(faces, axis, outside, side=side))

    def _check_ground_contact(self, axis, faces, *, station, direction):
        for offset in (0., .5, 1., 2., 3.5):
            t = station-direction*offset
            for side in (-2.5, 0., 2.5):
                point = axis.origin+t*axis.direction+side*axis.side
                ground = _source(point, 'Ground')
                deck = _deck_height(faces, axis, t, side=side)
                self.assertIsNotNone(ground)
                self.assertIsNotNone(deck)
                self.assertGreater(deck-ground, -.08)
                if offset == 0:
                    self.assertLess(abs(deck-ground), .15)
        for side in (-2.5, 0., 2.5):
            inside = station-direction*4
            left = _deck_height(faces, axis, inside-.01, side=side)
            right = _deck_height(faces, axis, inside+.01, side=side)
            self.assertIsNotNone(left)
            self.assertIsNotNone(right)
            self.assertAlmostEqual(left, right, delta=.03)

    def test_incomplete_axis_and_unexpected_dimensions_are_declined(self):
        raw = self.raws['22_26']
        rows = dict(raw['instances'])
        family = next(f for f in raw['families'] if '22_26/b/95' in f)
        parts = [instance_record(rows[u], self.models[rows[u][0]], key=u) for u in family]
        parts[0]['transform'][4] += 2
        self.assertFalse(lucerne.matches('vikendi', parts))
        self.assertIsNone(lucerne.build(parts, {'wall_0': np.ones((1, 3, 3))}, self.field))
        parts, old = self.groups['south'][0]
        bad = [dict(parts[0], origin_height_m=35.)]
        self.assertTrue(lucerne.matches('vikendi', bad))
        self.assertIsNone(lucerne.build(bad, old, self.field))
        self.assertIsNone(lucerne.build(parts, {}, self.field))
        class InvalidField:
            def sample(self, east, south, *, raw=False):
                return np.full(east.shape, np.nan)
        self.assertIsNone(lucerne.build(parts, old, InvalidField()))


if __name__ == '__main__':
    unittest.main()

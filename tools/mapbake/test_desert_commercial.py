import json
from pathlib import Path
import unittest

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from forms import prism
import desert_commercial as subject


def part(name, plan, *, origin=100., sections=()):
    return {'name': name, 'transform': [1., 0., 0., 1., 0., 0.],
            'origin_height_m': origin, 'outlines': [list(plan.exterior.coords)],
            'sections': [{'height_m': origin + z} for z in sections]}


def fixture():
    body = box(-7, -15, 6, 15)
    stair = box(6, -6, 10, 0)
    parts = [part(subject.BODIES[0], body, sections=[.5]),
             part(subject.BODIES[1], body, sections=[3.5, 7.5]),
             part(subject.BODIES[2], body, sections=[10.5, 14.5])]
    for height in (7.48, 10.98, 14.48):
        parts.append(part(subject.STAIR, stair, origin=100 + height,
                          sections=[-.3, 2.7]))
    old = {f'slab_{i}': prism(body, bottom=100+z-.22, top=100+z)
           for i, z in enumerate((.5, 3.5, 7.5, 10.68, 14.5))}
    old['slab_4'] = prism(body.union(stair), bottom=114.28, top=114.5)
    old['slab_5'] = prism(body.union(stair), bottom=116.96, top=117.18)
    old['wall_5'] = prism(box(6, -6, 6.2, 0), bottom=117.18, top=119.48)
    return parts, old, stair


def plan(faces):
    top = faces[:, :, 1].max()
    caps = faces[np.all(np.abs(faces[:, :, 1] - top) < .001, axis=1)]
    return unary_union([Polygon(t[:, [0, 2]]) for t in caps])


def sampled_family(transform, origin):
    # Outline and section heights measured in the 18_21 and 6_11 families.
    body = Polygon([(-7.13, -15.13), (.13, -15.13), (.13, -9.13),
                    (6.13, -9.13), (6.13, 15.13), (-7.13, 15.13)])
    stair = Polygon([(-10.09, -6.65), (-7.1, -6.7), (-7.1, 1.85), (-10.05, 1.86)])
    matrix = np.asarray(transform[:4]).reshape(2, 2)
    offset = np.asarray(transform[4:])
    world = lambda shape: Polygon(np.asarray(shape.exterior.coords) @ matrix + offset)
    body, stair = world(body), world(stair)
    parts = [part(name, body, origin=origin, sections=levels)
             for name, levels in zip(subject.BODIES, subject.LEVELS)]
    for height in (7.48, 10.98, 14.48):
        parts.append(part(subject.STAIR, stair, origin=origin+height, sections=[-.3, 2.7]))
    for p in parts:
        p['transform'] = transform[:]
    slabs = (body, body, body.union(stair), body.union(stair),
             body.union(stair), body.union(stair))
    old = {f'slab_{i}': prism(shape, bottom=origin+z-.22, top=origin+z)
           for i, (shape, z) in enumerate(zip(slabs, subject.SLAB_TOPS))}
    old['wall_5'] = prism(stair.buffer(-.1), bottom=origin+17.18, top=origin+19.48)
    return parts, old, stair


def actual_family(tile):
    from tiled_pipeline import architecture, packed_map
    from tiled_pipeline.model_blocks import read_slice
    from tiled_pipeline.resources import bounds, parse_key
    from rebuild import _faces

    root = Path('target/atlas-input/miramar')
    data = json.loads((root / 'prepass.json').read_bytes())['data']
    field = packed_map.open_field(root, data['field'])
    models = {}
    for span in data['models']['blocks'].values():
        models.update(read_slice(root / 'models.pack', span))
    job = next(item for item in data['jobs'] if item['id'] == tile)
    raw = packed_map.read_job(root, job['span'])
    rows = dict(raw['instances'])
    family = next(f for f in raw['families'] if any(
        models[rows[uid][0]]['name'] == subject.BODIES[0] for uid in f))
    local = dict(raw, families=[family], rock_outlines=[],
                 instances=[(uid, rows[uid]) for uid in family])
    actual = architecture.realize(local, models, bounds(parse_key(tile), field.origin))
    body = architecture.geometry(actual, field)
    group, = body['groups']
    nodes = [n for n in body['nodes'] if n['group'] == group['id']]
    return group['parts'], _faces(nodes, ([group], field))


class CommercialTest(unittest.TestCase):
    def test_sampled_family_with_walls_declines(self):
        cases = [([-0.154, .988, -.988, -.154, 4715.95, 5496.2], 198.15),
                 ([.98, .197, -.197, .98, 1573.54, 2898.35], 93.88)]
        for transform, origin in cases:
            with self.subTest(origin=origin):
                parts, old, stair = sampled_family(transform, origin)
                minimal = [{k: p[k] for k in ('name', 'transform', 'origin_height_m')}
                           for p in parts]
                self.assertTrue(subject.matches('miramar', minimal))
                body = Polygon(parts[0]['outlines'][0])
                walls = prism(body.difference(body.buffer(-.15)),
                              bottom=origin+17.18, top=origin+19.)
                old['wall_5'] = np.concatenate([old['wall_5'], walls])
                self.assertTrue(subject.build(parts, old, None) is None)

    @unittest.skipUnless(Path('target/atlas-input/miramar/prepass.json').exists(),
                         'offline Miramar sample unavailable')
    def test_offline_real_families_decline_to_remove_wall_support(self):
        for tile in ('18_21', '6_11'):
            with self.subTest(tile=tile):
                parts, old = actual_family(tile)
                self.assertTrue(subject.matches('miramar', parts))
                bodies, stairs, origin = subject._sources(parts)
                slab = subject._slab(old['slab_5'], origin + 17.18)
                escape = subject._plans(bodies, stairs, slab)
                self.assertIsNotNone(escape)
                removed = slab.difference(escape.buffer(.001))
                self.assertTrue(subject._supported_faces(old['wall_5'], removed, origin+17.18))
                self.assertTrue(subject.build(parts, old, None) is None)

    def test_declines_when_roof_platform_needs_the_slab(self):
        parts, old, _ = sampled_family([1., 0., 0., 1., 0., 0.], 100.)
        old['roof_5'] = prism(box(-6, -2, -2, 2), bottom=117.18, top=117.4)
        self.assertTrue(subject.build(parts, old, None) is None)

    def test_preserves_platform_over_the_fire_escape(self):
        parts, old, stair = fixture()
        old['roof_5'] = prism(stair.buffer(-.2), bottom=117.18, top=117.4)
        result = subject.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertIs(old['roof_5'], result['roof_5'])

    def test_declines_when_upper_walls_use_the_building_slab(self):
        parts, old, _ = sampled_family([1., 0., 0., 1., 0., 0.], 100.)
        body = Polygon(parts[0]['outlines'][0])
        wall = prism(body.difference(body.buffer(-.15)), bottom=117.18, top=119.)
        old['wall_5'] = np.concatenate([old['wall_5'], wall])
        self.assertTrue(subject.build(parts, old, None) is None)

    def test_remove_only_sixth_body_slab(self):
        parts, old, stair = fixture()
        self.assertTrue(subject.matches('miramar', parts))
        result = subject.build(parts, old, None)
        self.assertIsNotNone(result)
        self.assertLess(plan(result['slab_5']).symmetric_difference(stair).area, .01)
        self.assertEqual(np.dtype('float32'), result['slab_5'].dtype)
        for key in old:
            if key != 'slab_5':
                self.assertIs(old[key], result[key])
        faces = result['slab_5']
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0],
                                                        faces[:, 2] - faces[:, 0]), axis=1) > 0))

    def test_reject_mixed_and_unreviewed(self):
        parts, old, _ = fixture()
        self.assertFalse(subject.matches('erangel', parts))
        self.assertFalse(subject.matches('miramar', parts + [part('Other', box(0, 0, 2, 2))]))
        parts[1]['transform'][4] = 2
        self.assertFalse(subject.matches('miramar', parts))
        parts, old, _ = fixture()
        old['slab_5'] = prism(box(-20, -20, 20, 20), bottom=116.96, top=117.18)
        self.assertIsNone(subject.build(parts, old, None))
        parts, old, _ = fixture()
        parts[2]['sections'][1]['height_m'] += 1
        self.assertIsNone(subject.build(parts, old, None))
        parts, old, _ = fixture()
        del old['slab_4']
        self.assertIsNone(subject.build(parts, old, None))
        parts, old, _ = fixture()
        old['slab_4'] = prism(box(-7, -15, 6, 15), bottom=114.28, top=114.5)
        self.assertIsNone(subject.build(parts, old, None))


if __name__ == '__main__':
    unittest.main()

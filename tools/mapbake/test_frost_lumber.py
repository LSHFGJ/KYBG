import copy
import json
from pathlib import Path
import struct
import unittest

import numpy as np
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union
from tiled_pipeline import architecture, packed_map
from tiled_pipeline.model_blocks import read_slice
from tiled_pipeline.resources import bounds, parse_key

from forms import prism
import frost_lumber as lumber
from rebuild import _faces

ROOT = Path('target/atlas-input/vikendi')
GLB = Path('target/atlas-glb/vikendi/tiles/10_17.glb')


def top_shape(faces):
    top = np.max(faces[:, :, 1])
    triangles = faces[np.all(abs(faces[:, :, 1] - top) < .002, axis=1)]
    polys = [Polygon(t[:, [0, 2]]) for t in triangles]
    return unary_union([p for p in polys if p.is_valid and p.area > .00001])


def family_models(rows, model_index):
    ids = {r[0] for _, r in rows}
    models = {}
    for name in {model_index['ids'][i] for i in ids}:
        block = read_slice(ROOT / 'models.pack', model_index['blocks'][name])
        models.update({i: block[i] for i in ids if i in block})
    return models


def load_family(uid):
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    tile = uid.split('/')[0]
    job = next(j for j in data['jobs'] if j['id'] == tile)
    raw = read_slice(ROOT / 'jobs.pack', job['span'])
    family = next(g for g in raw['families'] if uid in g)
    rows = [(u, r) for u, r in raw['instances'] if u in family]
    models = family_models(rows, data['models'])
    local = dict(raw, families=[family], instances=rows, rock_outlines=[])
    field = packed_map.open_field(ROOT, data['field'])
    data = architecture.realize(local, models, bounds(parse_key(tile), field.origin))
    body = architecture.geometry(data, field)
    group = body['groups'][0]
    faces = _faces([n for n in body['nodes'] if n['group'] == group['id']], ([group], field))
    return group['parts'], faces


def glb_faces(name):
    with GLB.open('rb') as stream:
        magic, _, _, size, _ = struct.unpack('<4sIIII', stream.read(20))
        if magic != b'glTF':
            raise ValueError('invalid GLB')
        doc = json.loads(stream.read(size))
        length, kind = struct.unpack('<I4s', stream.read(8))
        blob = stream.read(length)
    primitive = next(m for m in doc['meshes'] if m['name'] == name)['primitives'][0]
    def accessor(index):
        a = doc['accessors'][index]
        view = doc['bufferViews'][a['bufferView']]
        dtype = {5123: '<u2', 5125: '<u4', 5126: '<f4'}[a['componentType']]
        width = {'SCALAR': 1, 'VEC3': 3}[a['type']]
        offset = view.get('byteOffset', 0) + a.get('byteOffset', 0)
        return np.frombuffer(blob, dtype=dtype, count=a['count'] * width, offset=offset).reshape(-1, width)
    vertices = accessor(primitive['attributes']['POSITION'])
    indices = accessor(primitive['indices']).ravel()
    return vertices[indices].reshape(-1, 3, 3)


@unittest.skipUnless((ROOT / 'prepass.json').exists() and GLB.exists(), 'offline data missing')
class LumberTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.parts, cls.old = load_family('10_17/b/18')

    def test_source_and_glb_confirm_phantom_floors(self):
        body = next(p for p in self.parts if p['name'] == lumber.BODY)
        machine = next(p for p in self.parts if p['name'] == lumber.MACHINE)
        center = Point(body['transform'][4:])
        prop = lumber._outline(machine)
        self.assertFalse(prop.covers(center))
        out = lumber.build(self.parts, self.old, None)
        self.assertIsNotNone(out)
        for name in ('slab_1', 'slab_2'):
            source, changed = top_shape(self.old[name]), top_shape(out[name])
            glb = glb_faces(name)
            level = self.old[name][:, :, 1].max()
            top = glb[np.all(abs(glb[:, :, 1] - level) < .002, axis=1)]
            glb_shape = unary_union([Polygon(t[:, [0, 2]]) for t in top
                                     if Polygon(t[:, [0, 2]]).area > .00001])
            self.assertTrue(source.covers(center))
            self.assertTrue(glb_shape.covers(center))
            self.assertLess(source.difference(glb_shape).area, 1)
            self.assertFalse(changed.covers(center))
            self.assertLess(changed.symmetric_difference(source.intersection(prop)).area, .02)
            self.assertLess(changed.area, 12)
        for name in self.old:
            if name not in ('slab_1', 'slab_2'):
                self.assertIs(self.old[name], out[name])

    def test_existing_small_opening_is_preserved(self):
        slab = self.old['slab_1']
        machine = next(p for p in self.parts if p['name'] == lumber.MACHINE)
        point = lumber._outline(machine).representative_point()
        hole = box(point.x - .2, point.y - .2, point.x + .2, point.y + .2)
        modified = dict(self.old, slab_1=prism(top_shape(slab).difference(hole),
                                                bottom=float(slab[:, :, 1].min()),
                                                top=float(slab[:, :, 1].max())))
        out = lumber.build(self.parts, modified, None)
        self.assertIsNotNone(out)
        self.assertFalse(top_shape(out['slab_1']).covers(point))

    def test_matching_and_refusals(self):
        lightweight = [{k: p[k] for k in ('name', 'transform', 'origin_height_m')}
                       for p in self.parts]
        self.assertTrue(lumber.matches('vikendi', lightweight))
        self.assertFalse(lumber.matches('erangel', lightweight))
        moved = copy.deepcopy(lightweight)
        next(p for p in moved if p['name'] == lumber.MACHINE)['transform'][4] += 1
        self.assertFalse(lumber.matches('vikendi', moved))
        self.assertFalse(lumber.matches('vikendi', [p for p in lightweight if p['name'] != lumber.MACHINE]))
        self.assertFalse(lumber.matches('vikendi', [{'name': 'SM_VK_HS_Warehouse_01_UPDATED'}]))
        bad = copy.deepcopy(self.parts)
        next(p for p in bad if p['name'] == lumber.BODY)['sections'].append({'height_m': 60})
        self.assertIsNone(lumber.build(bad, self.old, None))
        self.assertIsNone(lumber.build(self.parts, dict(self.old, slab_9=self.old['slab_1']), None))

    def test_second_placement_and_non_machine_family(self):
        parts, old = load_family('10_17/b/19')
        self.assertTrue(lumber.matches('vikendi', parts))
        self.assertIsNotNone(lumber.build(parts, old, None))
        parts, _ = load_family('10_17/b/20')
        self.assertFalse(lumber.matches('vikendi', parts))


if __name__ == '__main__':
    unittest.main()

import json
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline.terrain_grid import Field
from forms import Mesh
from mesh_io import read_mesh

import station_canopies as canopy

ROOT = Path('target/atlas-input/deston')
SAMPLES = (('26_18', '26_18/b/10'), ('5_25', '5_25/b/5'),
           ('25_18', '25_18/b/181'), ('24_16', '24_16/b/321'),
           ('23_16', '23_16/b/152'))


def read_slice(path, span):
    with path.open('rb') as stream:
        stream.seek(span[0])
        return json.loads(stream.read(span[1]))


def samples():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = {}
    for span in data['models']['blocks'].values():
        models.update(read_slice(ROOT / 'models.pack', span))
    field_data = data['field']
    field = Field(np.load(ROOT / 'heights.npy', mmap_mode='r'),
                  np.load(ROOT / 'surface.npy', mmap_mode='r'),
                  field_data['origin'], field_data['step'])
    result = []
    for tile, uid in SAMPLES:
        job = next(j for j in data['jobs'] if j['id'] == tile)
        raw = read_slice(ROOT / 'jobs.pack', job['span'])
        row = dict(raw['instances'])[uid]
        assert not any(uid in group for group in raw.get('families', []))
        part = instance_record(row, models[row[0]], key=uid)
        path = Path('target/atlas-glb/deston/tiles') / (tile + '.glb')
        result.append((part, read_mesh(path.read_bytes())))
    return result, field


@unittest.skipUnless((ROOT / 'prepass.json').exists(), 'offline data unavailable')
class StationCanopiesTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.samples, cls.field = samples()

    def test_real_positions_have_open_roof_and_two_supports(self):
        for part, layers in self.samples[:3]:
            with self.subTest(key=part['key']):
                result = canopy.build(part, layers, self.field)
                self.assertEqual({'roof_0', 'wall_0'}, set(result))
                mesh = Mesh(part)
                inverse = np.linalg.inv(mesh.basis)
                roof = (result['roof_0'] - mesh.origin) @ inverse
                posts = (result['wall_0'] - mesh.origin) @ inverse
                self.assertAlmostEqual(9.31, float(roof[:, :, 1].max()), delta=.01)
                self.assertGreater(float(roof[:, :, 2].max()), 8.2)
                self.assertLess(float(roof[:, :, 2].min()), -8.3)
                self.assertGreaterEqual(len(posts), 24)
                self.assertLessEqual(float(posts[:, :, 1].min()), .6)
                self.assertGreater(float(posts[:, :, 2].max()), -1.6)
                for faces in result.values():
                    self.assertEqual(np.dtype('<f4'), faces.dtype)
                    self.assertTrue(np.isfinite(faces).all())
                    self.assertTrue(np.all(np.linalg.norm(np.cross(
                        faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 0))
                center = mesh.world([[0, 0, 2]])[0]
                self.assertAlmostEqual(part['vertical_bounds_m'][1],
                    self.field.sample(center[0], center[2], raw=True), delta=.2)

    def test_unknown_shapes_and_existing_roof_are_untouched(self):
        part, layers = self.samples[0]
        self.assertIsNone(canopy.build(dict(part, name='unreviewed'), layers, self.field))
        self.assertIsNone(canopy.build(dict(part, transform=[0]*6), layers, self.field))
        self.assertIsNone(canopy.build(dict(part, transform=[1, 0, .5, 1, 0, 0]), layers, self.field))
        self.assertIsNone(canopy.build(dict(part, local_bounds_m=[0]*6), layers, self.field))
        mesh = Mesh(part)
        roof = mesh.world([[-1, 9.2, -1], [1, 9.2, -1], [0, 9.2, 1]])
        self.assertIsNone(canopy.build(part, {'roof_0': roof[None, :, :]}, self.field))
        occupied, existing = self.samples[3]
        self.assertIsNone(canopy.build(occupied, existing, self.field))

    def test_real_floating_posts_reach_ground(self):
        part, layers = self.samples[4]
        result = canopy.build(part, layers, self.field)
        self.assertIsNotNone(result)
        feet = result['wall_0'][:, :, 1].min()
        self.assertAlmostEqual(4.85, float(feet), delta=.12)
        mesh = Mesh(part)
        extension = (result['wall_0'][:12] - mesh.origin) @ np.linalg.inv(mesh.basis)
        bottom = extension[np.isclose(extension[:, :, 1], extension[:, :, 1].min(), atol=.01)]
        top = extension[np.isclose(extension[:, :, 1], 0, atol=.01)]
        np.testing.assert_allclose(bottom[:, [0, 2]].mean(axis=0),
                                   top[:, [0, 2]].mean(axis=0), atol=.02)

    def test_lands_on_nearest_surface_and_rejects_overhead_obstacle(self):
        part, _ = self.samples[1]
        mesh = Mesh(part)

        class Ground:
            def sample(self, east, south, *, raw=False):
                return part['origin_height_m'] - 3

        support = mesh.world([[-4, -1, -6], [4, -1, -6], [4, -1, -3], [-4, -1, -3]])
        plate = support[[[0, 1, 2], [0, 2, 3]]].astype('<f4')
        result = canopy.build(part, {'slab_0': plate}, Ground())
        self.assertIsNotNone(result)
        self.assertAlmostEqual(part['origin_height_m'] - 1,
                               float(result['wall_0'][:, :, 1].min()), delta=.01)
        obstruction = mesh.world([[-4, 3, -5], [4, 3, -5], [4, 3, -2], [-4, 3, -2]])
        blocked = obstruction[[[0, 1, 2], [0, 2, 3]]].astype('<f4')
        self.assertIsNone(canopy.build(part, {'slab_0': np.concatenate([plate, blocked])}, Ground()))
        wall = mesh.world([[-3, 1, -6], [-3, 5, -6], [-3, 5, -2], [-3, 1, -2]])
        wall = wall[[[0, 1, 2], [0, 2, 3]]].astype('<f4')
        self.assertIsNone(canopy.build(part, {'wall_0': wall}, Ground()))

        class TooLow:
            def sample(self, east, south, *, raw=False):
                return part['origin_height_m'] - 13

        self.assertIsNone(canopy.build(part, {}, TooLow()))


if __name__ == '__main__':
    unittest.main()

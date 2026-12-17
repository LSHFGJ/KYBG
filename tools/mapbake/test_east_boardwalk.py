import json
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from shapely.geometry import box
from tiled_pipeline.terrain_grid import Field

import east_boardwalk as boardwalk
from forms import prism
from mesh_io import read_mesh


class FieldAtLevel:
    def __init__(self, raw=31.4):
        self.raw = raw

    def sample(self, x, y, *, raw=False):
        return self.raw if raw else 30.


def synthetic():
    plan = box(0, 0, 8, 6)
    snapshot = SimpleNamespace(slug='vikendi', jobs={'27_19': {'decks': [list(plan.exterior.coords)]}},
                               field=FieldAtLevel(), detail=lambda key: {})
    site = ('27_19', 0, 31.4, (4., 3., 48.))
    return snapshot, site


class BoardwalkTests(unittest.TestCase):
    def run_case(self, snapshot, site, overview):
        with patch.object(boardwalk, 'SITES', (site,)), patch.object(boardwalk, 'read_mesh', side_effect=lambda x: x):
            return boardwalk.prepare(snapshot, overview)

    def test_adds_only_supported_empty_panels(self):
        snapshot, site = synthetic()
        result = self.run_case(snapshot, site, {})
        self.assertEqual([('27_19', 0)], [(key, index) for key, index, _ in result])
        faces = result[0][2]
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertAlmostEqual(31.4, float(faces[:, :, 1].max()), places=4)
        snapshot.field.raw = 27.
        self.assertEqual([], self.run_case(snapshot, site, {}))
        snapshot.slug = 'deston'
        self.assertEqual([], self.run_case(snapshot, site, {}))

    def test_existing_near_far_and_sloping_bridge_block_the_panel(self):
        snapshot, site = synthetic()
        occupied = prism(box(2, 1, 4, 4), bottom=28., top=29.)
        for near, far in [({'slab_0': occupied}, {}), ({}, {'City_27_19': occupied})]:
            snapshot.detail = lambda key: near
            self.assertEqual([], self.run_case(snapshot, site, far))
        sloping = np.array([[[2, 29, 1], [4, 30, 1], [4, 31, 4]]], dtype='<f4')
        snapshot.detail = lambda key: {'wall_0': sloping}
        self.assertEqual([], self.run_case(snapshot, site, {}))

    def test_shape_and_source_mesh_guard_against_stale_or_existing_data(self):
        snapshot, site = synthetic()
        snapshot.jobs['27_19']['decks'][0] = list(box(0, 0, 9, 6).exterior.coords)
        self.assertEqual([], self.run_case(snapshot, site, {}))
        snapshot, site = synthetic()
        snapshot.field = FieldAtLevel(34.)
        self.assertEqual([], self.run_case(snapshot, site, {}))


ROOT = Path('target/atlas-input/vikendi')
SOURCE = Path('target/atlas-glb/vikendi')


@unittest.skipUnless((ROOT/'prepass.json').exists() and (SOURCE/'overview_terrain.glb').exists(),
                     'requires the local Vikendi checkpoint and original tiles')
class ActualBoardwalkTests(unittest.TestCase):
    def test_actual_both_surfaces_and_no_overlap(self):
        data = json.loads((ROOT/'prepass.json').read_bytes())['data']
        jobs = {}
        for entry in data['jobs']:
            if entry['id'] not in ('27_19', '27_20'):
                continue
            with (ROOT/'jobs.pack').open('rb') as stream:
                stream.seek(entry['span'][0])
                jobs[entry['id']] = json.loads(stream.read(entry['span'][1]))
        grid = data['field']
        field = Field(np.load(ROOT/'heights.npy', mmap_mode='r'),
                      np.load(ROOT/'surface.npy', mmap_mode='r'), grid['origin'], grid['step'])
        def detail(key):
            return (SOURCE/'tiles'/f'{key}.glb').read_bytes()
        scene = SimpleNamespace(slug='vikendi', jobs=jobs, field=field, detail=detail)
        overview = read_mesh((SOURCE/'overview_terrain.glb').read_bytes())
        result = boardwalk.prepare(scene, overview)
        selected = {(key, index) for key, index, _ in result}
        # Index 8 remains covered until the sloping bridge replaces the old wall.
        expected = {('27_19', i) for i in (0, 1, 2, 4, 11, 12, 13, 16, 17, 18, 19, 20, 21, 22)}
        expected.add(('27_20', 1))
        self.assertEqual(expected, selected)
        self.assertNotIn(('27_19', 14), selected)
        self.assertNotIn(('27_20', 0), selected)
        for key, index, faces in result:
            self.assertTrue(np.isfinite(faces).all())
            near = read_mesh(detail(key))
            near['deck_0'] = np.concatenate([near.get('deck_0', faces[:0]), faces])
            with patch.object(boardwalk, 'read_mesh', return_value=near):
                repeated = boardwalk.prepare(scene, overview)
            self.assertNotIn((key, index), {(k, i) for k, i, _ in repeated})
        far = dict(overview)
        for key, _, faces in result:
            name = 'City_' + key
            far[name] = np.concatenate([far.get(name, faces[:0]), faces])
        self.assertEqual([], boardwalk.prepare(scene, far))

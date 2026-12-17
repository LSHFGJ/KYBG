import copy
import inspect
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import numpy as np
from port_slabs import (MAIN, WAREHOUSE, EAST_PORT, NORTH_PORT, WEST_PORT,
                        _bounds, _crane, _crane_bounds, _crane_junction, _decks, _engine, _guard_groups,
                        _limit_height, _site_match, _tower_support, _walkway,
                        build, matches)
from cranes import crane
from forms import Mesh


def fixture(counts):
    parts = []
    for name, count in counts.items():
        for i in range(count):
            pos = (4300., 7400.)
            if name in ('SM_Baltic_Crane_01_Base', 'SM_Baltic_Crane_01_Top'):
                pos = (4408.51, 7417.81)
            if name == 'SM_Baltic_HS_Warehouse_02':
                pos = ((4204.03, 7373.76), (4252.26, 7372.33))[i]
            x, z = pos
            parts.append(dict(name=name, transform=[0, 1, -1, 0, x, z],
                vertical_bounds_m=[-5.7, .3],
                outlines=[[(x, z), (x, z+5), (x-3, z+5),
                           (x-3, z), (x, z)]]))
    return parts


class PortSlabTests(unittest.TestCase):
    def test_baltic_crane_has_high_mast_at_rotated_pivot(self):
        for transform, origin in (([-.149, -.989, .989, -.149, 6189.61, 5907.2], 0.),
                                  ([.707, .707, -.707, .707, 4408.51, 7417.81], .2)):
            part = dict(name='SM_Baltic_Crane_01_Top', transform=transform,
                        local_bounds_m=[-5.36, -29.37, 20.15, 5.69, 49., 57.1],
                        origin_height_m=origin)
            faces = _crane(part)['wall_0']
            xy = faces[:, :, [0, 2]].reshape(-1, 2) - transform[4:]
            xy = xy @ np.linalg.inv(np.array(transform[:4]).reshape(2, 2))
            y = faces[:, :, 1].ravel() - origin
            at_mast = (abs(xy[:, 0]) < 2.) & (abs(xy[:, 1]) < 2.)
            self.assertGreater(y[at_mast].max(), 56.8)
            self.assertLessEqual(y.max(), 57.101)
            far = (abs(xy[:, 1]) > 20.) & (y > 37.) & (y < 41.)
            self.assertTrue(far.any())

    def test_tiger_crane_frame_remains_unchanged(self):
        part = dict(name='SM_Tiger_Dock_Crane_01_Top1',
                    transform=[-.874, .486, -.486, -.874, 6233.1, 5968.62],
                    local_bounds_m=[-18.12, -3.28, 25.15, 4.94, 3.28, 43.19],
                    origin_height_m=-12.57)
        mesh = Mesh(part)
        crane({**part, 'local_bounds_m': _crane_bounds(part)}, mesh)
        self.assertTrue(np.array_equal(mesh.faces('wall_0'), _crane(part)['wall_0']))

    def test_crane_junction_connects_base_to_jib(self):
        base = dict(name='SM_Baltic_Crane_01_Base',
            transform=[.574, .819, -.819, .574, 6189.62, 5907.19],
            local_bounds_m=[-11.72, -8.21, -3., 11.72, 12.09, 20.3], origin_height_m=-.13)
        top = dict(name='SM_Baltic_Crane_01_Top',
            transform=[-.149, -.989, .989, -.149, 6189.61, 5907.2],
            local_bounds_m=[-5.36, -29.37, 20.15, 5.69, 49., 57.1], origin_height_m=0.)
        faces = _crane_junction(base, top)['wall_0']
        self.assertLess(faces[:, :, 1].min(), 19.1)
        self.assertGreater(faces[:, :, 1].max(), 20.3)
        self.assertTrue(np.isfinite(faces).all())

    def test_walkway_supports_meet_ground_and_preserve_opening(self):
        part = dict(name='Baltic_SM_Walkway_Elevated6m',
            transform=[-1, 0, 0, -1, 4686.67, 4935.69], origin_height_m=-1.28,
            local_bounds_m=[0, -2.01, -3, 6, .07, 1.02])
        field = SimpleNamespace(sample=lambda *args: -1.2)
        out = _walkway(part, field)
        self.assertEqual(12, len(out['deck_0']))
        self.assertEqual(72, len(out['wall_0']))
        self.assertLessEqual(out['wall_0'][:, :, 1].min(), -1.2)
        self.assertAlmostEqual(-.46, out['wall_0'][:, :, 1].max(), places=4)
        self.assertAlmostEqual(-.26, out['deck_0'][:, :, 1].max(), places=4)
        unknown = _walkway(part, SimpleNamespace(sample=lambda *args: float('nan')))
        self.assertEqual({'deck_0'}, set(unknown))
        self.assertTrue(np.array_equal(out['deck_0'], unknown['deck_0']))

    def test_tower_support_reaches_below_ground_without_changing_wall(self):
        part = dict(transform=[0, 1, -1, 0, 4705., 4966.84], origin_height_m=-.03)
        wall = np.array([[[4704, -2.98, 4966], [4706, -2.98, 4966], [4705, 0, 4967]],
                         [[4704, -2.98, 4968], [4706, -2.98, 4968], [4705, 0, 4967]]], dtype='<f4')
        original = wall.copy()
        out = _tower_support(part, {'wall_0': wall}, SimpleNamespace(sample=lambda *args: -5.1))
        self.assertTrue(np.array_equal(original, wall))
        self.assertLess(out['wall_0'][:, :, 1].min(), -5.1)
        self.assertGreater(out['wall_0'][:, :, 1].max(), -2.98)

    def test_site_anchor_is_keyword_only_and_rejects_malformed_transforms(self):
        self.assertEqual(inspect.Parameter.KEYWORD_ONLY,
                         inspect.signature(_site_match).parameters['anchor'].kind)
        parts = fixture(NORTH_PORT)
        for part in parts:
            part['transform'][4:] = [4684.59, 4927.85]
        parts[0]['transform'][0] = float('nan')
        self.assertFalse(matches('erangel', parts))

    def test_guard_roofs_follow_nearest_guard(self):
        parts = [dict(name='SM_Baltic_HS_GuardPost_01', transform=[1, 0, 0, 1, x, 0])
                 for x in (0, 20)]
        parts += [dict(name='SM_Baltic_Roof_Sheet_01', transform=[1, 0, 0, 1, x, 0])
                  for x in (1, 19)]
        groups = _guard_groups(parts)
        self.assertEqual([[0, 1], [20, 19]],
                         [[p['transform'][4] for p in group] for group in groups])

    def test_height_limit_removes_collapsed_faces(self):
        faces = np.array([[[0, 3, 0], [1, 3, 0], [0, 3, 1]],
                          [[0, 3, 0], [0, 3, 1], [0, 2, 0]]], dtype='<f4')
        result = _limit_height({'roof_0': faces}, (0, 2))['roof_0']
        self.assertEqual(1, len(result))
        self.assertEqual(2, result[:, :, 1].max())

    def test_original_site_engine_bounds_stay_unchanged(self):
        field = SimpleNamespace(sample=lambda *args: 0)
        with patch('port_slabs.build_buildings', return_value={'groups': [], 'nodes': []}) as body, \
             patch('port_slabs.build_upper_envelopes', return_value=[]), \
             patch('port_slabs.build_roofs', return_value={'nodes': []}), \
             patch('port_slabs.architecture.batches', return_value=({}, {})):
            _engine(fixture(MAIN)[:1], field)
        self.assertEqual([4100, 7320, 4480, 7500], body.call_args.args[0]['bounds_m'])

    def test_west_port_rejects_other_sites_and_changed_family(self):
        parts = fixture(WEST_PORT)
        for part in parts:
            part['transform'][4:] = [2865.59, 5786.01]
        self.assertTrue(matches('erangel', parts))
        self.assertFalse(matches('erangel', parts[:-1]))
        self.assertFalse(matches('vikendi', parts))
        parts[0]['transform'][5] = 5900
        self.assertFalse(matches('erangel', parts))

    def test_north_port_matches_only_exact_reviewed_family(self):
        parts = fixture(NORTH_PORT)
        for part in parts:
            part['transform'][4:] = [4684.59, 4927.85]
        self.assertTrue(matches('erangel', parts))
        self.assertFalse(matches('erangel', parts[:-1]))
        parts[0]['transform'][4] += 500
        self.assertFalse(matches('erangel', parts))

    def test_north_port_keeps_warehouse_separate_from_docks(self):
        parts = fixture(NORTH_PORT)
        for part in parts:
            part['transform'][4:] = [4684.59, 4927.85]
        calls = []
        def engine(group, field):
            calls.append({p['name'] for p in group})
            return {}
        with patch('port_slabs._engine', side_effect=engine), \
             patch('port_slabs._open_warehouse', return_value={}), \
             patch('port_slabs._walkway', return_value={}):
            result = build(parts, {'roof_0': np.ones((1, 3, 3))}, object())
        self.assertEqual([{'SM_Baltic_Ex_Tower_01'}], calls)
        self.assertEqual({'deck_0', 'wall_0'}, set(result))

    def test_east_port_only_matches_reviewed_site_and_members(self):
        parts = fixture(EAST_PORT)
        for part in parts:
            part['transform'][4:] = [6208.27, 5915.77]
        self.assertTrue(matches('erangel', parts))
        self.assertFalse(matches('rondo', parts))
        self.assertFalse(matches('erangel', parts[:-1]))
        altered = copy.deepcopy(parts)
        altered[0]['transform'][4] = 6000
        self.assertFalse(matches('erangel', altered))

    def test_east_port_separates_docks_levees_cranes_and_tower(self):
        parts = fixture(EAST_PORT)
        for part in parts:
            part['transform'][4:] = [6208.27, 5915.77]
        engines, cranes = [], []
        def engine(group, field):
            engines.append({p['name'] for p in group})
            return {}
        def frame(part):
            cranes.append(part['name'])
            return {}
        with patch('port_slabs._engine', side_effect=engine), \
             patch('port_slabs._crane', side_effect=frame), \
             patch('port_slabs._crane_joint', return_value={}):
            result = build(parts, {'roof_0': np.ones((1, 3, 3))}, object())
        self.assertEqual({'Baltic_HS_Tower', 'SM_Baltic_Roof_Sheet_03'}, engines[0])
        self.assertEqual(4, len(cranes))
        self.assertEqual({'deck_0', 'wall_0'}, set(result))
        self.assertEqual(56 * 12, len(result['deck_0']))

    def test_engine_bounds_cover_rotated_bbox_and_outlines(self):
        part = dict(transform=[0, 1, -1, 0, 4700, 4950],
                    local_bounds_m=[-2, -4, 0, 3, 5, 8],
                    outlines=[[(4680, 4940), (4681, 4940),
                               (4681, 4941), (4680, 4940)]])
        self.assertEqual([4680, 4940, 4704, 4953], _bounds([part]))

    def test_source_family_matching_rejects_unknown_and_other_sites(self):
        for counts in (MAIN, WAREHOUSE):
            parts = fixture(counts)
            self.assertTrue(matches('erangel', parts))
            self.assertFalse(matches('deston', parts))
            self.assertFalse(matches('erangel', parts+[dict(name='unknown')]))
            changed = copy.deepcopy(parts)
            changed[0]['transform'][4] = 3500
            self.assertFalse(matches('erangel', changed))
            self.assertFalse(matches('erangel', parts[:-1]))

    def test_deck_preserves_rotated_footprint_and_source_heights(self):
        one = fixture(MAIN)[12]
        faces = _decks([one])['deck_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertGreater(len(faces), 0)
        self.assertAlmostEqual(-5.7, faces[:, :, 1].min(), places=5)
        self.assertAlmostEqual(.3, faces[:, :, 1].max(), places=5)
        self.assertAlmostEqual(3, np.ptp(faces[:, :, 0]), places=5)
        self.assertAlmostEqual(5, np.ptp(faces[:, :, 2]), places=5)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                       faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue((area > 1e-6).all())

    def test_cranes_are_separate_from_regular_and_docks(self):
        parts = fixture(MAIN)
        calls, frames = [], []
        def engine(group, field):
            calls.append({p['name'] for p in group})
            return {}
        def frame(part):
            frames.append(part['name'])
            return {}
        with patch('port_slabs._engine', side_effect=engine), \
             patch('port_slabs._crane', side_effect=frame), \
             patch('port_slabs._crane_joint', return_value={}):
            result = build(parts, {'wall_0': np.ones((1, 3, 3))}, object())
        self.assertEqual({'SM_Baltic_Crane_01_Base', 'SM_Baltic_Crane_01_Top'}, set(frames))
        self.assertTrue(all(not any(n.startswith('modularRoad_dock_') or n in frames
                                    for n in group) for group in calls))
        self.assertEqual({'deck_0', 'wall_0'}, set(result))

    def test_main_crane_frames_respect_placed_source_bounds(self):
        bounds = {'SM_Baltic_Crane_01_Base': [-11.72, -8.21, -3., 11.72, 12.09, 20.3],
                  'SM_Baltic_Crane_01_Top': [-5.36, -29.37, 20.15, 5.69, 49., 57.1]}
        for name, box in bounds.items():
            part = dict(name=name, transform=[.707, .707, -.707, .707, 4408.51, 7417.81],
                        local_bounds_m=box, origin_height_m=.2)
            faces = _crane(part)['wall_0']
            xy = (faces[:, :, [0, 2]].reshape(-1, 2) - [4408.51, 7417.81])
            local = xy @ np.linalg.inv([[.707, .707], [-.707, .707]])
            values = np.column_stack((local, faces[:, :, 1].ravel()-.2))
            self.assertTrue((values.min(axis=0) >= np.array(box[:3])-.003).all())
            self.assertTrue((values.max(axis=0) <= np.array(box[3:])+.003).all())
            areas = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                            faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue((areas > 1e-6).all())


if __name__ == '__main__':
    unittest.main()

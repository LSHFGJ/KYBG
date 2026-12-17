"""Regression checks for the surveyed one-sided Rondo crossing."""
import json
from pathlib import Path
import unittest

import numpy as np
from engine.normalize import instance_record
from tiled_pipeline import packed_map
from tiled_pipeline.model_blocks import read_slice

import canal_decks
import channel_spans
from mesh_io import read_mesh
from projections import measure, projection
from survey import heights

ROOT = Path('target/atlas-input/rondo')
TILE = Path('target/atlas-glb/rondo/tiles/21_19.glb')
OLD = {'wall_0': np.ones((1, 3, 3))}


def source():
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    models = {}
    for span in data['models']['blocks'].values():
        models.update(read_slice(ROOT / 'models.pack', span))
    field = packed_map.open_field(ROOT, data['field'])
    groups = {}
    for tile, number in (('21_19', 5), ('12_13', 49), ('9_15', 248)):
        span = next(j['span'] for j in data['jobs'] if j['id'] == tile)
        job = packed_map.read_job(ROOT, span)
        rows = dict(job['instances'])
        family = next(g for g in job['families'] if f'{tile}/b/{number}' in g)
        parts = [instance_record(rows[u], models[rows[u][0]], key=u) for u in family]
        groups[tile] = (parts, [rows[u] for u in family])
    return groups, models, field


@unittest.skipUnless((ROOT / 'prepass.json').is_file() and TILE.is_file(),
                     'offline Rondo source or current tile missing')
class CanalDecksTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.groups, cls.models, cls.field = source()

    def test_current_gap_and_rebuilt_crossing(self):
        parts, rows = self.groups['21_19']
        self.assertTrue(canal_decks.matches('rondo', parts))
        self.assertIsNone(channel_spans.build(parts, OLD, self.field))
        result = canal_decks.build(parts, OLD, self.field)
        self.assertIsNotNone(result)
        reversed_result = canal_decks.build(parts[::-1], OLD, self.field)
        np.testing.assert_array_equal(result['deck_0'], reversed_result['deck_0'])
        deck = result['deck_0']
        layout, frame = channel_spans._layout(parts)
        profile = channel_spans._profile(parts, layout, frame)
        side = np.array([profile.axis[1], -profile.axis[0]])
        for offset in (-3., 0., 3.):
            stations = np.linspace(-17.9, 26.9, 181)
            points = profile.origin + stations[:, None]*profile.axis + offset*side
            levels = heights(deck, points)
            ground = np.array([self.field.sample(*p) for p in points])
            self.assertTrue(np.isfinite(levels).all())
            self.assertLess(np.max(ground-levels), .1)
            self.assertLess(np.max(abs(np.diff(levels)/np.diff(stations))), .3)
        for sign, station in ((-1, 17.98), (1, 26.98)):
            points = profile.origin + sign*station*profile.axis + side*np.array([-3., 0., 3.])[:, None]
            ground = np.array([self.field.sample(*p) for p in points])
            self.assertLess(np.max(abs(heights(deck, points)-ground)), .1)
        self._check_current_gap(rows, deck)

    def _check_current_gap(self, rows, deck):
        grid = getattr(self.field, 'field', self.field)
        current = read_mesh(TILE.read_bytes()).get('deck_0', np.empty((0, 3, 3)))
        rebuilt = []
        for row in rows:
            plan = projection(self.models[row[0]])
            rr, cc = measure(row, plan, grid)
            points = np.column_stack((grid.origin[0]+(cc+.5)*grid.step,
                                      grid.origin[1]+(rr+.5)*grid.step))
            lo, hi = points.min(axis=0)-1, points.max(axis=0)+1
            nearby = current[(current[:, :, (0, 2)].max(axis=1) >= lo).all(axis=1) &
                             (current[:, :, (0, 2)].min(axis=1) <= hi).all(axis=1)]
            self.assertFalse(np.isfinite(heights(nearby, points)).any())
            rebuilt.append(int(np.isfinite(heights(deck, points)).sum()))
        # The first approach footprint lies beyond the steep shore.
        self.assertEqual([9, 10, 0, 13], rebuilt)

    def test_rejects_other_groups_existing_deck_and_bad_terrain(self):
        parts, _ = self.groups['21_19']
        for tile in ('12_13', '9_15'):
            self.assertFalse(canal_decks.matches('rondo', self.groups[tile][0]))
        self.assertFalse(canal_decks.matches('erangel', parts))
        self.assertFalse(canal_decks.matches('rondo', parts + [parts[0]]))
        self.assertIsNone(canal_decks.build(parts, {'deck_0': np.ones((1, 3, 3))}, self.field))
        self.assertIsNone(canal_decks.build(parts, {}, self.field))
        changed = [dict(p) for p in parts]
        changed[0]['origin_height_m'] += 1.
        self.assertIsNone(canal_decks.build(changed, OLD, self.field))

        class Buried:
            def sample(self, east, south, *, raw=False):
                return 100.

        self.assertIsNone(canal_decks.build(parts, OLD, Buried()))


if __name__ == '__main__':
    unittest.main()

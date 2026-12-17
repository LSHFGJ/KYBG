import unittest
from collections import defaultdict

import numpy as np
from shapely.geometry import Polygon
from tiled_pipeline import massing

import short_spans
import spline_links
from forms import Mesh
from survey import heights
from test_short_spans import ROOT, actual, read_slice


def source():
    import json

    part = next(p for p in actual()[0] if p['key'] == '27_19/b/3')
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    tile = next(j for j in data['jobs'] if j['id'] == '27_19')
    return part, read_slice(ROOT / 'jobs.pack', tile['span'])['decks']


def surface_area(faces):
    a, b, c = faces.astype(float).transpose(1, 0, 2)
    return np.maximum(0, np.cross(b-a, c-a)[:, 1]).sum() / 2


class SplineLinkTest(unittest.TestCase):
    def test_unrelated_spans_leave_the_original_rings_alone(self):
        rings = [[[0., 0.], [12., 0.], [12., 2.], [0., 0.]]]
        edits = (set(), [{'kind': 'town_span'}], {}, [('unrelated', {})])
        self.assertIs(rings, spline_links.adjusted_decks(rings, ([], None), edits))

    def test_transverse_strip_stops_at_both_shoulders(self):
        mesh = Mesh({'transform': [1, 0, 0, 1, 10, 35], 'origin_height_m': 3.})
        outline = Polygon([(-5, -10), (12, -10), (12, -5), (-5, -5)])
        banks = [[9., 9., 9.], [12., 12., 12.]]
        faces = spline_links.side_panels(mesh, outline, banks)
        points = np.array([[10., 27.], [6., 27.], [14., 27.]])
        values = heights(faces, points)
        self.assertFalse(np.isfinite(values[0]))
        np.testing.assert_allclose(values[1:], [9.7, 9.7], atol=.001)
        self.assertAlmostEqual((17 - 2 * short_spans.EDGE) * 5, surface_area(faces), places=4)

    @unittest.skipUnless((ROOT / 'prepass.json').exists(), 'requires the Vikendi checkpoint')
    def test_both_road_strips_retain_their_sides_without_steps(self):
        part, rings = source()
        field = actual()[1]
        fresh = short_spans.build([part], {'wall_0': []}, field)
        bridge = fresh['deck_0'].copy()
        old = massing.deck_mesh(dict(decks=rings), field)
        old_faces = np.asarray(old.positions)[old.indices].reshape(-1, 3, 3)
        mesh = Mesh(part)
        points = mesh.world([(x, 0, z) for z in (-8., 8.) for x in (-2., 0., 2.)])[:, ::2]
        level = heights(bridge, points)
        self.assertGreater(np.max(heights(old_faces, points)-level), 1.)
        group = {'id': 'g', 'parts': [part]}
        notes = [{'kind': 'short_span'}]
        layers = defaultdict(list)
        edits = (set(), notes, layers, [('g', fresh)])
        remaining = spline_links.adjusted_decks(rings, ([group], field), edits)
        self.assertEqual(4, len(rings) - len(remaining))
        self.assertFalse(massing.deck_mesh(dict(decks=remaining), field).indices)
        detail = np.concatenate([bridge, *layers['deck_0']])
        far = np.concatenate([d['deck_0'] for _, d in edits[3]])
        for faces in (detail, far):
            np.testing.assert_allclose(heights(faces, points), level, atol=.001)
            self.assertGreater(surface_area(faces), surface_area(bridge) + 50)
            a, b, c = faces.transpose(1, 0, 2)
            self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 1e-5))
        np.testing.assert_array_equal(far, detail)

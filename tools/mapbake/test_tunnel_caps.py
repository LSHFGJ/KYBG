"""Verify the tunnel cap against the placed group and exported triangles."""
import json
from pathlib import Path
import unittest

import numpy as np

import tunnel_caps as caps
from survey import heights

ROOT = Path('target/atlas-input/karakin')
GLB = Path('target/atlas-glb/karakin/tiles/1_2.glb')


def placements():
    parts = [dict(name=name, transform=[1, 0, 0, 1, x, z], origin_height_m=y)
             for name, (x, z, y) in caps.ANCHORS.items()]
    parts.extend(dict(name=caps.TUNNEL, transform=[1, 0, 0, 1, x, z], origin_height_m=y)
                 for x, z, y in caps.TUNNEL_POSITIONS)
    return parts


class MatchTest(unittest.TestCase):
    def test_only_reviewed_group_and_placement_match(self):
        parts = placements()
        self.assertTrue(caps.matches('karakin', parts))
        self.assertFalse(caps.matches('miramar', parts))
        self.assertFalse(caps.matches('karakin', parts[:-1]))
        parts[0]['transform'][0] = .9
        self.assertFalse(caps.matches('karakin', parts))
        parts[0]['transform'][0] = 1
        parts[0]['transform'][4] += 1
        self.assertFalse(caps.matches('karakin', parts))


@unittest.skipUnless((ROOT / 'prepass.json').is_file() and GLB.is_file(), 'requires Karakin data')
class ExportTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from tiled_pipeline import architecture, packed_map
        from tiled_pipeline.model_blocks import read_slice
        from tiled_pipeline.resources import bounds, parse_key
        from rebuild import _faces
        from mesh_io import read_mesh

        data = json.loads((ROOT / 'prepass.json').read_text())['data']
        models = {}
        for span in data['models']['blocks'].values():
            models.update(read_slice(ROOT / 'models.pack', span))
        cls.field = packed_map.open_field(ROOT, data['field'])
        span = next(j['span'] for j in data['jobs'] if j['id'] == '1_2')
        raw = packed_map.read_job(ROOT, span)
        placed = architecture.realize(raw, models, bounds(parse_key('1_2'), cls.field.origin))
        body = architecture.geometry(placed, cls.field)
        group = next(g for g in body['groups'] if '1_2/b/9' in g['keys'])
        nodes = [n for n in body['nodes'] if n['group'] == group['id']]
        cls.parts = group['parts']
        cls.old = _faces(nodes, ([group], cls.field))
        cls.exported = read_mesh(GLB.read_bytes())

    def test_real_roof_and_bunker_are_preserved_selectively(self):
        points = np.array([[490.47, 685.94], [490.44, 696.91], [490.44, 711.12], [490.52, 722.12],
                           [490.46, 733.04], [490.38, 756.23]])
        original = heights(self.old['roof_0'], points)
        np.testing.assert_allclose(np.full(6, caps.TOP), original, atol=.02)
        np.testing.assert_allclose(original, heights(self.exported['roof_0'], points), atol=.02)
        fresh = caps.build(self.parts, self.old, self.field)
        self.assertIsNotNone(fresh)
        result = heights(fresh['roof_0'], points)
        self.assertAlmostEqual(caps.TOP, result[0], delta=.02)
        self.assertTrue(np.isneginf(result[1:]).all())
        for key in self.old.keys() - {'roof_0'}:
            np.testing.assert_array_equal(self.old[key], fresh[key])

    def test_changed_geometry_and_source_height_are_rejected(self):
        altered = dict(self.old, roof_0=self.old['roof_0'][:-1])
        self.assertIsNone(caps.build(self.parts, altered, self.field))
        parts = [dict(p) for p in self.parts]
        tunnel = next(p for p in parts if p['name'] == caps.BRANCH)
        tunnel['vertical_bounds_m'] = [7.43, 22.25]
        self.assertIsNone(caps.build(parts, self.old, self.field))


if __name__ == '__main__':
    unittest.main()

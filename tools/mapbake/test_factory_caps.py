import unittest
from unittest.mock import patch

import numpy as np

import factory_caps as caps


def part(name, x, z, *, height=11.7):
    return {'name': name, 'transform': [1, 0, 0, 1, x, z],
            'origin_height_m': height, 'local_bounds_m': [-1, -1, 0, 1, 1, 1],
            'roof_facets': [{'outlines': [[(x-1, z-1), (x+1, z-1),
                                           (x+1, z+1), (x-1, z+1)]]}]}


def fixture():
    parts = []
    for name, count in caps.SIGNATURE.items():
        parts.extend(part(name, 6865.9, 4613.47) for _ in range(count))
    main = next(p for p in parts if p['name'] == caps.MAIN)
    main['local_bounds_m'][-1] = 13.74
    main['roof_facets'][0]['outlines'] = [[(6843,4597), (6889,4597),
                                          (6889,4629), (6843,4629)]]
    facade = next(p for p in parts if p['name'] == caps.PREFIX + '_Facade_02')
    facade['local_bounds_m'][-1] = 16.95
    for p, xy in zip((p for p in parts if p['name'] == caps.CHIMNEY), caps.CHIMNEYS):
        p['transform'][4:] = list(xy)
        p['origin_height_m'] = 18.15
        p['local_bounds_m'][-1] = 14.19
        x, z = xy
        p['roof_facets'][0]['outlines'] = [[(x-1,z-1),(x+1,z-1),(x+1,z+1),(x-1,z+1)]]
    tank = next(p for p in parts if p['name'] == caps.TANK)
    tank['transform'][4:] = [6883.13, 4633.16]
    tank['origin_height_m'] = 6.2
    tank['local_bounds_m'][-1] = 19.63
    tank['roof_facets'][0]['outlines'] = [[(6882,4632),(6884,4632),(6884,4634),(6882,4634)]]
    roof = np.tile(np.array([[[6843.54,32.04,4596.84],[6889.51,32.36,4596.84],
                              [6843.54,32.04,4636.99]]], dtype='<f4'), (244, 1, 1))
    wall = np.tile(np.array([[[6843.4,25.85,4606.69],[6845,29.8,4606.69],
                              [6845,25.85,4615.52]]], dtype='<f4'), (560, 1, 1))
    shafts = []
    for (x, z), count in zip(caps.CHIMNEYS, (45, 47, 46, 49)):
        face = [[x+1,29.8,z], [x+1,29.8,z+.2], [x+1,32.34,z]]
        shafts.extend([face] * count)
    return parts, {'roof_6': roof, 'wall_5': wall, 'wall_6': np.array(shafts, dtype='<f4'),
                   'slab_-1': np.ones((1,3,3), dtype='<f4')}


class FactoryCapsTest(unittest.TestCase):
    def setUp(self):
        parts, _ = fixture()
        self.placement = patch.object(caps, 'PLACEMENTS', caps._placement_digest(parts))
        self.placement.start()
        self.addCleanup(self.placement.stop)

    def test_replaces_raised_cap_and_preserves_other_layers(self):
        parts, old = fixture()
        self.assertTrue(caps.matches('erangel', parts))
        result = caps.build(parts, old, None, group={})
        self.assertIsNotNone(result)
        self.assertIn('roof_4', result)
        self.assertIn('roof_6', result)
        self.assertNotIn('roof_0', result)
        self.assertIs(old['slab_-1'], result['slab_-1'])
        self.assertIs(old['wall_6'], result['wall_6'])
        self.assertAlmostEqual(29.8, float(result['wall_5'][:,:,1].max()), places=2)
        self.assertAlmostEqual(25.85, float(result['wall_5'][:,:,1].min()), places=2)
        heights = result['roof_4'][:, :, 1]
        self.assertAlmostEqual(25.36, float(heights.min()), places=2)
        self.assertAlmostEqual(25.83, float(heights.max()), places=2)
        self.assertAlmostEqual(32.34, float(result['roof_6'][:,:,1].max()), places=2)
        self.assertAlmostEqual(25.44, float(result['wall_4'][:,:,1].min()), places=2)
        self.assertAlmostEqual(25.85, float(result['wall_4'][:,:,1].max()), places=2)
        for key in ('roof_4', 'roof_6', 'wall_4', 'wall_5'):
            faces = result[key]
            self.assertTrue(np.isfinite(faces).all())
            cross = np.cross(faces[:,1]-faces[:,0], faces[:,2]-faces[:,0])
            self.assertTrue((np.linalg.norm(cross, axis=1) > 1e-7).all())

    def test_rejects_unknown_map_group_and_source(self):
        parts, old = fixture()
        self.assertFalse(caps.matches('rondo', parts))
        self.assertFalse(caps.matches('erangel', parts[:-1]))
        parts[0]['transform'][0] += .1
        self.assertFalse(caps.matches('erangel', parts))
        parts[0]['transform'][0] -= .1
        old['roof_6'] = old['roof_6'][:1]
        self.assertIsNone(caps.build(parts, old, None))

    def test_chimney_cap_keeps_center_open(self):
        parts, _ = fixture()
        chimney = next(p for p in parts if p['name'] == caps.CHIMNEY)
        triangles = caps._chimney_cap(chimney)
        from shapely.geometry import Point, Polygon
        center = Point(*chimney['transform'][4:])
        self.assertFalse(any(Polygon(t[:, [0, 2]]).covers(center) for t in triangles))

    def test_wall_clipping_preserves_lower_faces(self):
        low = [[0, 27, 0], [1, 27, 0], [0, 28, 0]]
        crossing = [[0, 28, 0], [1, 29, 0], [1, 28, 0]]
        high = [[0, 29, 0], [1, 29, 0], [0, 30, 0]]
        clipped = caps._clip_wall(np.array([low, crossing, high]), 28.65)
        np.testing.assert_array_equal(low, clipped[0])
        self.assertEqual(3, len(clipped))
        self.assertAlmostEqual(28.65, float(clipped[:, :, 1].max()), places=2)
        cross = np.cross(clipped[:, 1] - clipped[:, 0], clipped[:, 2] - clipped[:, 0])
        self.assertTrue((np.linalg.norm(cross, axis=1) > 1e-7).all())

    def test_shafts_connect_edges_and_preserve_other_surfaces(self):
        parts, old = fixture()
        marker = np.ones((1, 3, 3), dtype='<f4')
        old['roof_0'] = old['deck_2'] = marker
        result = caps.build(parts, old, None)
        self.assertIs(marker, result['roof_0'])
        self.assertIs(marker, result['deck_2'])
        chimney = next(p for p in parts if p['name'] == caps.CHIMNEY)
        edge = caps._shaft_edges(old)[:1]
        faces = caps._shaft_faces(chimney, edge, low=25.85, high=29.8)
        np.testing.assert_allclose(faces[0, 1, [0, 2]], edge[0, 1, [0, 2]], atol=.001)
        self.assertAlmostEqual(25.85, float(faces[:, :, 1].min()), places=2)
        self.assertAlmostEqual(29.8, float(faces[:, :, 1].max()), places=2)

    def test_missing_support_or_wall_edges_declines_replacement(self):
        parts, old = fixture()
        main = next(p for p in parts if p['name'] == caps.MAIN)
        main['roof_facets'] = [{'outlines': [[(0, 0), (1, 0), (1, 1), (0, 1)]]}]
        self.assertIsNone(caps.build(parts, old, None))
        parts, old = fixture()
        old['wall_6'] = old['wall_6'][:-1]
        self.assertIsNone(caps.build(parts, old, None))


if __name__ == '__main__':
    unittest.main()

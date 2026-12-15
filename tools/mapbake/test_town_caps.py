import unittest

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

import town_caps as caps


class TownCapsTest(unittest.TestCase):
    def parts(self):
        transform = [1, 0, 0, 1, 3123.89, 2683.58]
        parts = []
        for name, count in caps.NAMES.items():
            for _ in range(count):
                parts.append({'name': name, 'transform': transform,
                              'origin_height_m': 30.88 if name == caps.TRIM + '01' else 22.97,
                              'local_bounds_m': list(caps.BOUNDS)})
        x, z = transform[4:]
        outer = [(-21.91, .46), (-22., .61), (.5, .61), (.53, -3.01),
                 (.84, -3.07), (.84, -15.11), (-13.46, -15.2),
                 (-13.54, -14.99), (-21.98, -14.99), (-21.91, .46)]
        hole = [(-18.15, -14.27), (-18.15, -9.87), (-21.1, -9.87),
                (-21.1, -14.27), (-18.15, -14.27)]
        parts[0]['roof_facets'] = [{'shade': .81, 'outlines': [
            [(x+a, z+b) for a, b in ring] for ring in (outer, hole)]}]
        return parts

    def test_restores_wings_without_covering_measured_opening(self):
        result = caps.build(self.parts(), {}, None)
        roof = result['roof_0']
        top = [Polygon(face[:, (0, 2)]) for face in roof
               if np.allclose(face[:, 1], 31.10, atol=.01)]
        projection = unary_union(top)
        x, z = 3123.89, 2683.58
        self.assertTrue(projection.covers(Point(x-16, z-6)))
        self.assertTrue(projection.covers(Point(x-6, z-8)))
        self.assertFalse(projection.intersects(Point(x-19.5, z-12)))
        self.assertFalse(projection.intersects(Point(x-23, z-6)))
        self.assertGreater(projection.area, 300)

    def test_rejects_missing_or_malformed_roof_projection(self):
        parts = self.parts()
        del parts[0]['roof_facets']
        self.assertIsNone(caps.build(parts, {}, None))
        parts = self.parts()
        parts[0]['roof_facets'][0]['outlines'].pop()
        self.assertIsNone(caps.build(parts, {}, None))

    def test_measured_rotated_site_and_mixed_neighbor(self):
        parts = self.parts()
        matrix = np.array([[-.891, -.454], [.454, -.891]])
        origin = np.array([2325.88, 2430.84])
        old_origin = np.array([3123.89, 2683.58])
        for part in parts:
            part['transform'] = [-.891, -.454, .454, -.891, *origin]
        rings = parts[0]['roof_facets'][0]['outlines']
        parts[0]['roof_facets'][0]['outlines'] = [
            (np.asarray(ring) - old_origin) @ matrix + origin for ring in rings]
        result = caps.build(parts, {}, None)
        self.assertIsNotNone(result)
        top = [Polygon(face[:, (0, 2)]) for face in result['roof_0']
               if np.allclose(face[:, 1], 31.10, atol=.01)]
        projection = unary_union(top)
        self.assertTrue(projection.covers(Point(np.array([-16., -6.]) @ matrix + origin)))
        self.assertFalse(projection.intersects(Point(np.array([-19.5, -12.]) @ matrix + origin)))
        parts.append({'name': 'SM_Tiger_Town_07', 'transform': parts[0]['transform']})
        self.assertFalse(caps.matches('taego', parts))

    def test_restores_roof_and_preserves_existing_geometry(self):
        old = {'roof_0': np.array([[[0, 0, 0], [1, 0, 0], [0, 0, 1]]], dtype='<f4'),
               'wall_0': np.ones((1, 3, 3), dtype='<f4')}
        result = caps.build(self.parts(), old, None)
        np.testing.assert_array_equal(old['roof_0'], result['roof_0'][:1])
        self.assertIs(old['wall_0'], result['wall_0'])
        roof = result['roof_0'][1:]
        self.assertEqual(np.dtype('<f4'), roof.dtype)
        self.assertTrue(np.all(np.linalg.norm(np.cross(roof[:, 1]-roof[:, 0], roof[:, 2]-roof[:, 0]), axis=1) > 0))
        self.assertAlmostEqual(31.10, float(roof[:, :, 1].max()), places=2)

    def test_rejects_other_map_mixed_group_and_bad_bounds(self):
        parts = self.parts()
        self.assertFalse(caps.matches('rondo', parts))
        self.assertFalse(caps.matches('taego', parts + [{'name': 'SM_Tiger_Town_07', 'transform': [1, 0, 0, 1, 0, 0]}]))
        parts[0]['local_bounds_m'] = [0] * 6
        self.assertIsNone(caps.build(parts, {}, None))


if __name__ == '__main__':
    unittest.main()

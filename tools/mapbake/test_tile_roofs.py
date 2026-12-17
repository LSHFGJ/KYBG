import unittest
import numpy as np
import tile_roofs


def fixture():
    counts = {'SM_Tiger_Palace_gongpo_01': 13, 'SM_Tiger_Palace_giwa_1F': 6,
              'SM_Tiger_Palace_giwa_1F_corner': 4, 'SM_roof_giwa_windboard': 2,
              'SM_Tiger_Temple_Palace_Corridor_01': 1}
    parts = [{'name': n, 'transform': [1, 0, 0, 1, 8, 0],
              'origin_height_m': 93} for n, count in counts.items() for _ in range(count)]
    brackets = [p for p in parts if p['name'] == 'SM_Tiger_Palace_gongpo_01']
    for p, (x, z) in zip(brackets, [(0,-6), (0,6), (16,-6), (16,6)]):
        p['transform'][4:] = [x,z]
    for x in range(0, 16, 4):
        parts.append({'name': 'SM_roof_giwa_long', 'transform': [1, 0, 0, 1, x, 0],
                      'origin_height_m': 100, 'local_bounds_m': [-.03, -7.01, -4.32, 4.03, 7.01, .11]})
    walls = []
    for x in (.2, 15.8):
        for z in (-5.8, 5.8):
            a, b, c, d = [(x+u,95.68,z+v) for u,v in [(-.12,-.12),(.12,-.12),(.12,.12),(-.12,.12)]]
            walls.extend([[a,b,c],[a,c,d]])
    return parts, {'wall_0': np.array(walls, dtype='<f4')}


class TileRoofTest(unittest.TestCase):
    def test_column_needs_real_bearing_area_under_its_base(self):
        corners = [(0, 0), (.10, 0), (.10, .10), (0, .10)]
        def contact(width):
            a, b, c, d = (0, 8, 0), (width, 8, 0), (width, 8, .1), (0, 8, .1)
            walls = np.array([[a, b, c], [a, c, d]])
            return tile_roofs._wall_contact({"wall_0": walls}, corners, 8.)
        self.assertTrue(contact(.09))
        self.assertFalse(contact(.064))

    def test_sloped_thin_roof_and_source_supported_columns(self):
        parts, old = fixture()
        self.assertTrue(tile_roofs.matches('taego', parts))
        result = tile_roofs.build(parts, old, None, existing=old)
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(old['wall_0'], result['wall_0'][:len(old['wall_0'])])
        roof, walls = result['roof_0'], result['wall_0'][len(old['wall_0']):]
        self.assertEqual(48, len(walls))
        self.assertAlmostEqual(100 - 4.32 * 5.75 / 7 - .1, walls[:,:,1].max(), places=4)
        self.assertAlmostEqual(95.68, walls[:,:,1].min(), places=2)
        self.assertAlmostEqual(100, roof[:,:,1].max())
        self.assertLess(roof[:,:,1].min(), 95.68)
        for layer in (roof, walls):
            self.assertEqual(np.dtype('<f4'), layer.dtype)
            self.assertTrue(np.all(np.linalg.norm(np.cross(layer[:,1]-layer[:,0], layer[:,2]-layer[:,0]),axis=1)>0))
        self.assertEqual(24, len(roof))
        for panel in (roof[:12], roof[12:]):
            normals = np.cross(panel[:,1]-panel[:,0], panel[:,2]-panel[:,0])
            self.assertTrue(np.all(normals[:2,1] < 0))
            self.assertTrue(np.all(normals[2:4,1] > 0))

    def test_missing_support_or_mixed_or_existing_roof_is_rejected(self):
        parts, old = fixture()
        self.assertFalse(tile_roofs.matches('rondo', parts))
        self.assertFalse(tile_roofs.matches('taego', parts + [{'name':'unknown','transform':[1,0,0,1,0,0]}]))
        self.assertIsNone(tile_roofs.build(parts, {'roof_0':np.ones((1,3,3))}, None, existing=old))
        self.assertIsNone(tile_roofs.build(parts, old, None))
        self.assertIsNone(tile_roofs.build(parts, {'wall_0':old['wall_0'][:-2]}, None, existing=old))
        collision = {'wall_0':np.array([[[2,99,0],[3,99,0],[2,99,1]]])}
        self.assertIsNone(tile_roofs.build(parts, old, None, existing=collision))
        bracket = next(p for p in parts if p['name'] == 'SM_Tiger_Palace_gongpo_01')
        bracket['transform'][4:] = [8, 0]
        self.assertIsNone(tile_roofs.build(parts, old, None, existing=old))
        bracket['transform'][4:] = [0, -6]
        parts[-1]['origin_height_m'] += 2
        self.assertIsNone(tile_roofs.build(parts, old, None, existing=old))


if __name__ == '__main__':
    unittest.main()

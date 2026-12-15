import unittest

import numpy as np

import river_spans as bridge


def part(name, transform, height=24.59):
    return dict(name=name, transform=transform, origin_height_m=height,
                local_bounds_m=bridge.BOUNDS[name], outlines=[])


def rondo():
    return [part(bridge.SPAN, [-.882, .471, -.471, -.882, x, z])
            for x, z in [(3005.64, 7338.05), (3040.95, 7319.22),
                         (2970.37, 7356.87), (3076.23, 7300.4)]] + [
        part(bridge.END, [.882, -.471, .471, .882, 3085.04, 7295.7]),
        part(bridge.EDGE, [-.882, .471, -.471, -.882, 3085.04, 7295.7])]


class RiverSpansTest(unittest.TestCase):
    def test_match_is_map_location_and_component_specific(self):
        parts = rondo()
        brief = [{k: p[k] for k in ('name', 'transform')} for p in parts]
        self.assertTrue(bridge.matches('rondo', brief))
        self.assertFalse(bridge.matches('taego', brief))
        self.assertFalse(bridge.matches('rondo', brief[:-1]))
        brief.append({'name': 'unrelated', 'transform': [1, 0, 0, 1, 0, 0]})
        self.assertFalse(bridge.matches('rondo', brief))

    def test_actual_bridge_decks_join_and_keep_open_sides(self):
        parts = rondo()
        out = bridge.build(parts, {'roof_0': np.ones((1, 3, 3))}, None)
        self.assertEqual(60, len(out['deck_0']))
        self.assertAlmostEqual(24.71, float(out['deck_0'][:, :, 1].max()), places=2)
        self.assertEqual(144, len(out['wall_0']))
        for triangles in out.values():
            self.assertEqual(np.dtype('<f4'), triangles.dtype)
            self.assertTrue(np.isfinite(triangles).all())
            self.assertTrue(np.all(np.linalg.norm(np.cross(triangles[:, 1]-triangles[:, 0],
                                                          triangles[:, 2]-triangles[:, 0]), axis=1) > 1e-5))
        first = parts[0]['transform']
        endpoint = np.array(first[4:]) + 40 * np.array(first[:2])
        self.assertLess(np.linalg.norm(endpoint - np.array(parts[2]['transform'][4:])), .1)

    def test_taego_spans_and_source_piers(self):
        starts = [5356.11, 5396.11, 5436.10, 5476.10, 5518.92, 5558.92,
                  5598.91, 5638.91, 5678.88, 5718.88, 5758.87, 5798.87]
        parts = [part(bridge.SPAN, [1, 0, 0, .98, x, 1738.52], 16.07) for x in starts]
        for x, direction in [(5526.08, 1), (5508.93, -1), (5688.89, 1),
                             (5668.89, -1), (5848.85, 1)]:
            parts.append(part(bridge.END, [direction, 0, 0, .98 * direction, x, 1738.52], 16.07))
        for x in (5403.72, 5507.14, 5627.49, 5760.4):
            p = part(bridge.PIER, [1, 0, 0, 1, x, 1738.52], 16.05)
            p['outlines'] = [[(x-2, 1733), (x+2, 1733), (x+2, 1744),
                              (x-2, 1744), (x-2, 1733)]]
            parts.append(p)
        self.assertTrue(bridge.matches('taego', parts))
        result = bridge.build(parts, {'roof_0': np.ones((1, 3, 3))}, None)
        self.assertEqual(204, len(result['deck_0']))
        self.assertAlmostEqual(16.19, float(result['deck_0'][:, :, 1].max()), places=2)
        self.assertAlmostEqual(-2.21, float(result['wall_0'][:, :, 1].min()), places=2)

    def test_reject_unknown_model_dimensions(self):
        parts = rondo()
        parts[0]['local_bounds_m'] = [0, 0, 0, 1, 1, 1]
        with self.assertRaises(ValueError):
            bridge.build(parts, {'roof_0': np.ones((1, 3, 3))}, None)
        with self.assertRaises(ValueError):
            bridge.build(rondo(), {}, None)


if __name__ == '__main__':
    unittest.main()

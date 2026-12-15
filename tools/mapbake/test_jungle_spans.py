import unittest

import numpy as np

import jungle_spans as spans


def part(name, transform, bounds, *, height=8.2):
    return dict(name=name, transform=transform, origin_height_m=height,
                local_bounds_m=bounds)


class JungleSpansTest(unittest.TestCase):
    def test_match_limits_and_mixed_groups(self):
        p = part('SavageBridge01a', [.087, -.996, .996, .087, 1536.3, 1270.89],
                 [-.57, 0, -.51, 26.79, 67.67, 41.92])
        self.assertTrue(spans.matches('sanhok', [p]))
        self.assertFalse(spans.matches('erangel', [p]))
        self.assertFalse(spans.matches('sanhok', [p, dict(p, name='unknown')]))
        self.assertFalse(spans.matches('sanhok', [dict(p, name='SM_DES_SavageBridge_02a')]))
        self.assertFalse(spans.matches('sanhok', [dict(p, transform=[0, 0, 0, 0, 0, 0])]))
        self.assertTrue(spans.belongs('SavageBridgeSupport'))
        self.assertFalse(spans.belongs('SavageBridge01a'))

    def test_actual_end_and_span_join_at_road_elevation(self):
        a = part('SavageBridge01a', [.087, -.996, .996, .087, 1536.3, 1270.89],
                 [-.57, 0, -.51, 26.79, 67.67, 41.92])
        d = part('SavageBridge01d', [-.087, .996, -.996, -.087, 1538.58, 1244.77],
                 [-.06, 0, -1.57, 26.28, 10.86, 2.1])
        from forms import Mesh
        center_a = Mesh(a).world([[13.11, spans.ROAD, 0]])[0]
        center_d = Mesh(d).world([[13.11, spans.ROAD, 0]])[0]
        self.assertLess(np.linalg.norm(center_a-center_d), .05)
        result = spans.build([a, d])
        deck = result['deck_0']
        self.assertAlmostEqual(10.3, float(deck[:, :, 1].max()), places=4)
        self.assertIn('wall_0', result)
        self.assertGreater(float(result['wall_0'][:, :, 1].max()), 49)
        self.assert_mesh(result)

    def test_only_complete_alternate_families_receive_an_approach(self):
        t = [1, 0, 0, 1, 0, 0]
        end = part("SavageBridge_02d", t, [-.15, 0, -1.99, 26.37, 10.85, 2.1], height=5)
        span = part("SM_DES_SavageBridge_02b", t, [-.41, -.67, -.58, 26.63, 67.62, 17.9])
        self.assertFalse(spans.matches("sanhok", [span, span]))
        self.assertTrue(spans.matches("sanhok", [span, span, end, end]))
        class Road:
            def sample(self, x, z):
                return 6.25
        deck = spans.build([end], field=Road())["deck_0"].reshape(-1, 3)
        self.assertAlmostEqual(6.25, float(deck[deck[:, 2] > 10.85, 1].max()), places=4)
        self.assertAlmostEqual(7.1, float(deck[deck[:, 2] < 0, 1].max()), places=4)

    def test_support_is_open_and_reaches_deck(self):
        p = part('SavageBridgeSupport', [.866, -.5, .5, .866, 933.68, 2252],
                 [-21.76, -.44, -.08, 1.6, 8.58, 33.98], height=-25.26)
        result = spans.build([p])
        faces = result['wall_0']
        self.assertAlmostEqual(8.72, float(faces[:, :, 1].max()), places=4)
        self.assertAlmostEqual(-25.34, float(faces[:, :, 1].min()), places=4)
        self.assertEqual(36, len(faces))
        self.assert_mesh(result)

    def assert_mesh(self, result):
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertGreater(len(faces), 0)
            area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                           faces[:, 2]-faces[:, 0]), axis=1)
            self.assertTrue(np.all(area > 0))


if __name__ == '__main__':
    unittest.main()

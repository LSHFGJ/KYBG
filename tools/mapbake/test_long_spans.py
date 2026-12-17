import unittest
import numpy as np
import long_spans as bridge


def part(name, transform, height):
    bounds = bridge.BOUNDS[name]
    x, z = transform[4:]
    return {'name': name, 'transform': transform, 'origin_height_m': height,
            'local_bounds_m': bounds, 'outlines': [[(x-1,z-1),(x+1,z-1),
                                                    (x+1,z+1),(x-1,z+1)]]}


class Field:
    def sample(self, east, south, *, raw=False):
        return 15.4 if east > 4000 else 27.4


def family():
    return [part(name, list(t), height) for name, t, height in bridge.FAMILIES[0]]


class LongSpansTest(unittest.TestCase):
    def test_family_and_exception(self):
        parts = family()
        self.assertTrue(bridge.matches('taego', parts))
        self.assertFalse(bridge.matches('rondo', parts))
        self.assertFalse(bridge.matches('taego', parts[:-1]))
        changed = family()
        changed[0]['transform'][4] += 2
        self.assertFalse(bridge.matches('taego', changed))

    def test_deck_is_open_and_tractors_retained(self):
        layers = bridge.build(family(), {'wall_0': np.ones((1,3,3))}, Field())
        self.assertIn('deck_0', layers)
        self.assertIn('wall_0', layers)
        deck = layers['deck_0']
        self.assertGreater(len(deck), 30)
        self.assertGreater(float(deck[:, :, 1].min()), 26.7)
        self.assertLessEqual(float(deck[:, :, 1].max()), 29.9)
        for tris in layers.values():
            self.assertEqual(np.dtype('<f4'), tris.dtype)
            area = np.linalg.norm(np.cross(tris[:,1]-tris[:,0], tris[:,2]-tris[:,0]),axis=1)
            self.assertTrue(np.all(area > 1e-5))
        walls = layers['wall_0'].reshape(-1, 3)
        for east, south in [(1476.75,3899.54), (1707.4,3736.49)]:
            near = np.hypot(walls[:,0]-east, walls[:,2]-south)<4
            self.assertGreater(int(near.sum()), 10)
            self.assertGreater(float(walls[near,1].max()), 31.0)

    def test_second_bridge_and_height_guard(self):
        parts = [part(n, list(t), h) for n, t, h in bridge.FAMILIES[1]]
        self.assertTrue(bridge.matches('taego', parts))
        self.assertIsNotNone(bridge.build(parts, {'wall_0': np.ones((1,3,3))}, Field()))
        parts[0]['origin_height_m'] += 1
        self.assertIsNone(bridge.build(parts, {'wall_0': np.ones((1,3,3))}, Field()))

    def test_abutments_reach_ground(self):
        from forms import Mesh
        end_specs = [bridge.FAMILIES[0][2], bridge.FAMILIES[1][0],
                     bridge.FAMILIES[2][0],
                     (bridge.END, (.8136,-.5814,.5814,.8136,1416.35,3935.79),28.5)]
        for spec in end_specs:
            end = part(spec[0], list(spec[1]), spec[2])
            family_parts = next(([part(n, list(t), h) for n,t,h in family]
                                 for family in bridge.FAMILIES
                                 if any(bridge._same(end, item) for item in family)), None)
            self.assertIsNotNone(family_parts)
            deck = bridge.build(family_parts, {'wall_0': np.ones((1,3,3))}, Field())['deck_0']
            target = Mesh(end).world([(-32, 0, 0)])[0]
            vertices = deck.reshape(-1, 3)
            close = np.linalg.norm(vertices[:, [0,2]] - target[[0,2]], axis=1) < .02
            self.assertTrue(close.any())
            self.assertAlmostEqual(Field().sample(target[0],target[2]) + .05,
                                   float(vertices[close,1].max()), places=2)

    def test_understructure_supports_independent_piers(self):
        from forms import Mesh
        from shapely.geometry import Point, Polygon
        stations = ((0, (12.60, 65.10)), (3, (46.89, 93.89)),
                    (4, (.80, 47.50, 100.01)))
        for index, xs in stations:
            span = family()[index]
            faces = bridge._part_mesh(span, Field()).faces('wall_0')
            local = (faces - Mesh(span).origin) @ np.linalg.inv(Mesh(span).basis)
            bottom = [Polygon(t[:, [0, 2]]) for t in local
                      if np.allclose(t[:, 1], -6.24, atol=.01)]
            for x in xs:
                self.assertTrue(any(poly.covers(Point(x, 0)) for poly in bottom))
            self.assertFalse(any(poly.covers(Point(25, 0)) for poly in bottom))
            self.assertGreater(float(faces[:, :, 1].min()), 8.6)

    def test_eastern_piers_and_main_deck(self):
        from forms import Mesh
        from shapely.geometry import Point, Polygon
        parts = [part(n, list(t), h) for n,t,h in bridge.FAMILIES[1]]
        for index, stations in ((1, (53.5,92.5,131.5)),
                                (3, (30.49,69.5,108.5))):
            span = parts[index]
            mesh = bridge._part_mesh(span, Field())
            local = (mesh.faces('wall_0') - Mesh(span).origin) @ np.linalg.inv(Mesh(span).basis)
            bottom = [Polygon(t[:,[0,2]]) for t in local
                      if np.allclose(t[:,1], -6.24, atol=.01)]
            for x in stations:
                self.assertTrue(any(poly.covers(Point(x, 0)) for poly in bottom))
            deck = mesh.faces('deck_0')
            self.assertAlmostEqual(16.2, float(np.median(deck[:,:,1].max(axis=1))), delta=.7)

    def test_gap_and_ambiguous_terrain(self):
        from forms import Mesh
        spec = bridge.FAMILIES[3][0]
        end = part(spec[0], list(spec[1]), spec[2])
        old = {'wall_0': np.ones((1,3,3))}
        deck = bridge.build([end], old, Field())['deck_0']
        local = (deck - Mesh(end).origin) @ np.linalg.inv(Mesh(end).basis)
        self.assertLessEqual(float(local[:,:,2].max()), 12.41)
        class UnknownField:
            def sample(self, east, south, *, raw=False):
                return float('nan')
        self.assertIsNone(bridge.build([end], old, UnknownField()))
        self.assertIsNone(bridge.build([end], old, None))

    def test_end_and_unsupported(self):
        end = [part(name,list(t),height) for name,t,height in bridge.FAMILIES[2]]
        self.assertTrue(bridge.matches('taego',end))
        self.assertFalse(bridge.matches('taego',[]))
        self.assertIsNone(bridge.build([], {}, Field()))
        deck = bridge.build(end, {'wall_0': np.ones((1,3,3))}, Field())['deck_0']
        self.assertAlmostEqual(17.24, float(deck[:,:,1].max()), places=2)

if __name__ == '__main__':
    unittest.main()

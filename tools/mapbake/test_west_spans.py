import copy
import unittest

import numpy as np
from shapely.geometry import Point, Polygon
from forms import Mesh
import west_spans as west

SITES = {
    'SM_NE_L_CSBridge_01': [(-1,2258.65,6502.92),(-1,2221.06,6489.31),(-1,2296.26,6516.55),(1,2333.87,6530.18),(1,2371.46,6543.79),(-1,2333.87,6530.18)],
    'SM_NE_L_CSBridge_01A': [(-1,2174.06,6472.29),(1,2418.45,6560.80)],
    'SM_NE_L_CSBridge_01B': [(1,2174.06,6472.29),(-1,2418.45,6560.80)],
    'SM_NE_M_Bridge_Pilla': [(1,2183.41,6475.84),(1,2220.97,6489.44),(-1,2277.56,6509.62),(-1,2409.10,6557.26),(-1,2371.55,6543.66),(-1,2315.17,6523.25)],
    'SM_NE_Concrete_Floor_01': [(1,2183.41,6475.90),(1,2220.97,6489.50),(-1,2277.56,6509.55),(-1,2409.10,6557.20),(-1,2371.55,6543.60),(-1,2315.17,6523.18)],
    'SM_DO_CoveredWoodStack': [(1,2330.20,6522.39)],
}


def parts():
    result = []
    for name, sites in SITES.items():
        for direction, east, south in sites:
            basis = [.94,.341,-.341,.94]
            if name == west.FLOOR:
                basis = [.275,-.759,.511,.185]
            if name == west.WOOD:
                basis = [-.171,.985,-.985,-.171]
            t = [direction*x for x in basis]+[east,south]
            height = -4.24 if name == west.FLOOR else 14.29 if name == west.PIER else 14.07 if name == west.WOOD else 14.31
            p = dict(name=name, transform=t, origin_height_m=height, local_bounds_m=west.BOUNDS[name][:])
            m = Mesh(p)
            a,b,_,c,d,_ = p['local_bounds_m']
            ring = m.world([(a,0,b),(c,0,b),(c,0,d),(a,0,d)])
            p['outlines'] = [ring[:,(0,2)].tolist()]
            result.append(p)
    return result


class Field:
    def sample(self, east, south, *, raw=False):
        x = (np.array([east,south]) - [2333.87,6530.18]) @ np.array([.94,.341]) / (.94**2+.341**2)
        if raw:
            return 14.4
        floors = [(2183.41,6475.90,10.65), (2220.97,6489.50,-2.79),
                  (2277.56,6509.55,-11.73), (2409.10,6557.20,11.62),
                  (2371.55,6543.60,-2.81), (2315.17,6523.18,-10.48)]
        for e, n, ground in floors:
            if np.hypot(east-e, south-n) < 9:
                return ground
        return 12.49 if x < -150 else 12.87 if x > 70 else -12.


def heights(faces, east, south):
    values = []
    for face in faces:
        p = Polygon(face[:,(0,2)])
        if p.area > 1e-5 and p.buffer(.002).covers(Point(east,south)):
            a = np.column_stack((face[:,0],face[:,2],np.ones(3)))
            values.append(float(np.linalg.solve(a,face[:,1]) @ [east,south,1]))
    return values


class WestTest(unittest.TestCase):
    def test_bridge(self):
        group = parts()
        self.assertTrue(west.matches('rondo', group))
        result = west.build(group, {'wall_0': np.ones((1,3,3))}, Field())
        self.assertIsNotNone(result)
        m = Mesh(next(p for p in group if p['name']==west.SPAN and p['transform'][:2]==[.94,.341] and p['transform'][4]==2333.87))
        for x in (-160,-120,-80,-40,0,40,80):
            e,_,s = m.world([(x,0,0)])[0]
            self.assertAlmostEqual(14.43, max(heights(result['deck_0'],e,s)),delta=.03)
        e,_,s = m.world([(-100,0,0)])[0]
        self.assertFalse(any(-3 < h < 11 for h in heights(result['wall_0'],e,s)))
        for x in (west._banks(group,m)[0][0], west._banks(group,m)[1][1]):
            e,_,s = m.world([(x,0,0)])[0]
            self.assertAlmostEqual(Field().sample(e,s),max(heights(result['deck_0'],e,s)),delta=.05)
        for part in (p for p in group if p['name']==west.PIER):
            levels = heights(result['wall_0'],*part['transform'][4:])
            self.assertTrue(any(abs(h-13.73)<.05 for h in levels))
        wood = next(p for p in group if p['name'] == west.WOOD)
        wood_levels = heights(result['wall_0'], *wood['transform'][4:])
        self.assertTrue(any(abs(y - 16.15) < .05 for y in wood_levels))
        for part in (p for p in group if p['name'] == west.FLOOR):
            levels = heights(result['wall_0'], *part['transform'][4:])
            self.assertTrue(any(abs(y + 6.64) < .05 for y in levels))
            ground = Field().sample(*part['transform'][4:])
            if ground < -6.64:
                self.assertTrue(any(ground - .2 <= y <= ground for y in levels))
        self.assertLess(sum(len(a) for a in result.values()), 1000)
        for arr in result.values():
            self.assertEqual('<f4',arr.dtype.str)
            self.assertTrue(np.all(np.linalg.norm(np.cross(arr[:,1]-arr[:,0],arr[:,2]-arr[:,0]),axis=1)>1e-5))

    def test_sloped_ground_uses_lowest_sample_with_bounded_mesh(self):
        class Slope(Field):
            def sample(self, east, south, *, raw=False):
                if not raw and np.hypot(east-2277.56, south-6509.55) < 9:
                    return -11.73 + .15 * (east-2277.56)
                return super().sample(east, south, raw=raw)
        group = parts()
        result = west.build(group, {'wall_0': np.ones((1,3,3))}, Slope())
        floor = next(p for p in group if p['name'] == west.FLOOR and abs(p['transform'][4]-2277.56) < .01)
        mesh = Mesh(floor)
        l,b,_,r,t,_ = floor['local_bounds_m']
        samples = mesh.world([(x,0,z) for x in np.linspace(l,r,9) for z in np.linspace(b,t,7)])
        minimum = min(Slope().sample(e,n) for e,_,n in samples)
        base = min(heights(result['wall_0'],*floor['transform'][4:]))
        self.assertAlmostEqual(minimum-.08, base, delta=.01)
        self.assertLess(sum(len(a) for a in result.values()), 1000)

    def test_source_height_and_bounds_guard_all_part_types(self):
        group = parts()
        for name in SITES:
            for key in ('origin_height_m', 'local_bounds_m'):
                changed = copy.deepcopy(group)
                part = next(p for p in changed if p['name'] == name)
                if key == 'origin_height_m':
                    part[key] += .1
                else:
                    part[key][0] -= .1
                self.assertTrue(west.matches('rondo', changed))
                self.assertIsNone(west.build(changed, {'wall_0':np.ones((1,3,3))}, Field()), (name, key))
        self.assertIsNone(west.build(group, {}, Field()))
        self.assertIsNone(west.build(group, {'wall_0':np.ones((1,3,3))}, None))

    def test_rejects_exceptions(self):
        group = parts()
        self.assertFalse(west.matches('taego',group))
        for mutation in ('position','rotation','name'):
            changed = copy.deepcopy(group)
            if mutation == 'position': changed[0]['transform'][4] += 2
            if mutation == 'rotation': changed[0]['transform'][0] += .2
            if mutation == 'name': changed[-1]['name'] = 'unrelated'
            self.assertFalse(west.matches('rondo',changed))
        class BadField(Field):
            def sample(self, east, south, *, raw=False):
                return 0 if raw else super().sample(east, south)
        self.assertIsNone(west.build(group, {'wall_0':np.ones((1,3,3))}, BadField()))
        class MissingGround(Field):
            def sample(self, east, south, *, raw=False):
                if not raw and np.hypot(east-2277.56, south-6509.55) < 9:
                    return float('nan')
                return super().sample(east, south, raw=raw)
        self.assertIsNone(west.build(group, {'wall_0':np.ones((1,3,3))}, MissingGround()))
        changed = copy.deepcopy(group); changed[-1]['local_bounds_m'][0] -= 1
        self.assertIsNone(west.build(changed, {'wall_0':np.ones((1,3,3))}, Field()))

if __name__ == '__main__':
    unittest.main()

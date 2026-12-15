import copy
import unittest

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
import market_roofs as roofs


POSITIONS = [(-2.37,-6.44),(-.29,-1.02),(-5.56,-6.4),(-19.14,-3.08),
             (-8.85,-6.4),(-12.12,-6.4),(-15.4,-6.4),(-18.68,-6.41),
             (-1.79,-3.09),(-20.57,-1.07),(-18.45,-6.43),(-18.45,-6.39),
             (-19.08,-9.78),(-20.56,-11.81),(-2.39,-6.34),(-1.77,-9.77),
             (-.3,-11.75),(-1.74,-3.04),(-19.15,-3.04)]
CORNERS = [(-2.23,-6.43),(1.15,1.05),(-18.6,-6.41),(-22.05,.95),
           (-22.,-13.87),(1.22,-13.79)]
MATRICES = [(.21,1.15,-.98,.18),(.51,.7,-.83,.54),(1.12,0,0,1),
    (-.5,.7,-.82,-.56),*((1.09,0,0,1),)*4,(.51,.7,-.83,.52),
    (-.5,.68,-.82,-.58),(-.24,1.14,-.98,-.2),(-.23,-1.15,.98,-.2),
    (-.51,-.7,.79,-.61),(-.5,-.69,.79,-.61),(.22,-1.16,.98,.19),
    (.51,-.69,.82,.58),(.51,-.69,.82,.58),(0,-2.24,-1,0),(0,-2.24,-.82,0),
    (1,0,0,1.49),(.56,.77,-.91,.68),(-1,0,0,-1.49),
    (-.56,.77,-.91,-.68),(-.56,-.77,.91,-.68),(.56,-.77,.92,.67),
    (0,1.12,-1.44,0)]


def ring(coords):
    return [(100+x, 200+z) for x,z in coords]


def parts():
    body = {'name': 'SM_Tiger_HS_Commercial_02', 'transform': [1,0,0,1,100,200],
            'origin_height_m': 7., 'vertical_bounds_m': [4.,13.67],
            'local_bounds_m': [-22.22,-13.98,-3.,1.37,1.13,6.67],
            'roof_facets': [{'shade': .81, 'outlines': [
                ring([(-22.16,1.07),(1.29,1.07),(1.2,.99),(1.2,-13.81),
                      (-22.08,-13.81),(-22.08,.99),(-22.16,1.07)]),
                ring([(-10,-6),(-8,-6),(-8,-4),(-10,-4),(-10,-6)])]}]}
    result = [body]
    matrices = iter(MATRICES)
    for name, locs in [('SM_Tiger_HS_Roof_trim_A_01', POSITIONS),
                       ('SM_Tiger_HS_Roof_trim_A_03', CORNERS),
                       ('store-front_roof', [(-11.78,-12.4)])]:
        result.extend({'name': name, 'transform': [*next(matrices),100+x,200+z]}
                      for x,z in locs)
    return result


class Field:
    def sample(self, east, south, *, raw=False):
        return 13.7 if raw else 7.


def projection(faces):
    return unary_union([Polygon(face[:,(0,2)]) for face in faces])


class MarketRoofTest(unittest.TestCase):
    def test_repairs_roof_and_preserves_projected_opening_and_old(self):
        old = {'wall_0': np.array([[[80,7,190],[80,10,190],[80,7,191]]], dtype='<f4')}
        result = roofs.build(parts(), old, Field())
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(old['wall_0'], result['wall_0'])
        faces = result['roof_0']
        self.assertGreater(projection(faces).area, 150)
        self.assertFalse(projection(faces).intersects(Point(91,195)))
        self.assertTrue(projection(faces).contains(Point(84,196)))
        np.testing.assert_allclose(faces[:,:,1],13.67,atol=.001)
        self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0]),axis=1)>0))

    def test_rejects_unverified_placements_and_bad_source(self):
        p=parts()
        self.assertTrue(roofs.matches('taego',p))
        self.assertFalse(roofs.matches('rondo',p))
        q=copy.deepcopy(p); q[1]['transform'][4]+=1
        self.assertFalse(roofs.matches('taego',q))
        q=copy.deepcopy(p); q[1]['transform'][:4]=[-1,0,0,-1]
        self.assertFalse(roofs.matches('taego',q))
        self.assertFalse(roofs.matches('taego',p+[{'name':'other','transform':[1,0,0,1,0,0]}]))
        q=copy.deepcopy(p); q[0]['roof_facets'][0]['outlines'][0]=ring([(0,0),(1,0),(0,1),(0,0)])
        self.assertIsNone(roofs.build(q,{},Field()))
        class Low(Field):
            def sample(self,east,south,*,raw=False): return 7.
        self.assertIsNone(roofs.build(p,{},Low()))

    def test_self_intersecting_opening_and_existing_roof_are_preserved(self):
        p = parts()
        p[0]['roof_facets'][0]['outlines'].append(ring([
            (-17,-8),(-15,-6),(-17,-6),(-15,-8),(-17,-8)]))
        old_roof = np.array([[[86,11,191],[87,11,191],[86,11,192]]], dtype='<f4')
        result = roofs.build(p, {'roof_0':old_roof}, Field())
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(old_roof, result['roof_0'][:1])
        added = projection(result['roof_0'][1:])
        self.assertFalse(added.intersects(Point(84,192.2)))
        self.assertLess(added.intersection(projection(old_roof)).area, 1e-6)


if __name__ == '__main__':
    unittest.main()

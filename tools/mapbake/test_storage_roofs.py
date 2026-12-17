import copy
import unittest
import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union
import storage_roofs as roofs

# Surveyed placements in the storage model's local frame, rounded to centimetres.
LOCATIONS = {
    '02': [(-2.14,-.15), (2.40,-3.78), (2.35,.13), (-2.16,2.31)],
    '05': [(-1.99,-.66), (2.21,-1.07), (2.24,-3.27), (2.19,.64),
           (2.16,2.10), (-1.95,-2.11), (-1.95,3.56), (-1.95,1.82)],
    '06': [(-1.97,-1.37), (-1.93,-3.57), (-1.95,-2.86), (2.21,-1.85),
           (2.23,-2.56), (2.18,-.36), (2.15,2.84), (2.17,1.35),
           (2.13,3.55), (-1.95,2.86), (-1.97,.34), (-1.93,1.04)],
    '07': [(.09,-3.94), (.09,-.05)],
}


def world(x, y, z):
    return [100-z, 14.24+y, 200+x]


def ring(bounds):
    x0, z0, x1, z1 = bounds
    return [(world(x, 0, z)[0], world(x, 0, z)[2]) for x, z in
            [(x0,z0),(x1,z0),(x1,z1),(x0,z1),(x0,z0)]]


def parts():
    body = {'name': roofs.BODY, 'transform': [0, 1, -1, 0, 100, 200],
            'origin_height_m': 14.24, 'local_bounds_m': [-2.37,-3.98,-2.62,2.56,3.98,3.12],
            'roof_facets': [{'shade': .56, 'outlines': [ring((.05,-3.96,2.34,3.97))]},
                {'shade': .69, 'outlines': [ring((2.28,-3.89,2.41,3.87))]},
                {'shade': .81, 'outlines': [ring((-1.3,-3.63,2.27,3.73)),
                                             ring((.21,-3.34,2.14,-1.25)),
                                             ring((.20,1.17,2.14,3.50))]},
                {'shade': .94, 'outlines': [ring((-2.3,-3.97,.15,3.97))]}]}
    result = [body]
    for suffix, positions in LOCATIONS.items():
        for x, z in positions:
            a = -.82 if suffix == '07' else (-1 if x > 0 else 1)
            d = -.8 if suffix == '07' else (.906 if x > 0 else -.906)
            result.append({'name': roofs.PREFIX+suffix,
                           'transform': [a,0,0,d,100-z,200+x],
                           'origin_height_m': 17.32 if suffix == '07' else (16.21 if suffix == '02' else 16.3)})
    return result


def triangle(points):
    return np.asarray([[world(*point) for point in points]], dtype='<f4')


def projection(faces):
    return unary_union([Polygon(face[:, (0,2)]) for face in faces if Polygon(face[:, (0,2)]).area > 1e-8])


class StorageRoofTest(unittest.TestCase):
    def test_preserves_holes_and_old_roof_without_overlap(self):
        fragment = triangle([(-2.2,2.1,-2.0),(-1.6,2.4,-2.0),(-1.6,2.4,-1.0)])
        old = {'roof_0': fragment, 'wall_0': np.empty((0,3,3), dtype='<f4')}
        result = roofs.build(parts(), old, None)
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(fragment, result['roof_0'][:1])
        generated = result['roof_0'][1:]
        normals = np.cross(generated[:,1]-generated[:,0], generated[:,2]-generated[:,0])
        self.assertTrue(np.all(normals[:,1] > 0))
        added = projection(generated)
        self.assertLess(added.intersection(projection(fragment)).area, 1e-5)
        for x, z in [(1,-2), (1,2)]:
            e, _, s = world(x, 0, z)
            self.assertFalse(added.contains(Point(e,s)))
        self.assertLessEqual(float(result['roof_0'][:,:,1].max()), 17.36)

    def test_clips_protruding_walls_but_keeps_low_wall(self):
        low = triangle([(-2,0,0),(-2,1,0),(-2,0,1)])
        high = triangle([(-2,-1.7,0),(-2,3.12,0),(-2,3.12,1)])
        result = roofs.build(parts(), {'wall_0': np.concatenate([low,high])}, None)
        self.assertIsNotNone(result)
        walls = result['wall_0']
        np.testing.assert_array_equal(low, walls[:1])
        self.assertLessEqual(float(walls[:,:,1].max()), 14.24+2.18)
        self.assertLessEqual(float(walls[:,:,1].min()), 14.24-1.69)
        deeper = triangle([(-2,-3.5,0),(-2,3.12,0),(-2,3.12,1)])
        self.assertIsNotNone(roofs.build(parts(), {'wall_0': deeper}, None))

    def test_rejects_mixed_displaced_and_unverified_source(self):
        p = parts()
        self.assertTrue(roofs.matches('erangel', p))
        self.assertFalse(roofs.matches('rondo', p))
        self.assertFalse(roofs.matches('erangel', p + [{'name':'Ex_Roof01','transform':[1,0,0,1,0,0]}]))
        other = copy.deepcopy(p)
        other[1]['transform'][4] += 1
        self.assertFalse(roofs.matches('erangel', other))
        other = copy.deepcopy(p)
        notch = [(.05,-3.96),(.05,3.97),(2.34,3.97),(2.34,0),
                 (2.09,0),(2.09,-2),(2.34,-2),(2.34,-3.96),(.05,-3.96)]
        other[0]['roof_facets'][0]['outlines'] = [[(world(x,0,z)[0], world(x,0,z)[2]) for x,z in notch]]
        self.assertIsNone(roofs.build(other, {}, None))
        other = copy.deepcopy(p)
        other[0]['roof_facets'][0]['outlines'] = []
        self.assertIsNone(roofs.build(other, {}, None))
        other = copy.deepcopy(p)
        other[0]['roof_facets'][2]['outlines'].pop()
        self.assertIsNone(roofs.build(other, {}, None))
        extra = triangle([(1,2.9,0),(1,3.1,0),(1,2.9,1)])
        self.assertIsNone(roofs.build(p, {'wall_0': extra}, None))
        obstructed = triangle([(1,2.6,-2.5),(1.5,2.4,-2.5),(1.5,2.4,-2.0)])
        self.assertIsNone(roofs.build(p, {'roof_0': obstructed}, None))
        other = copy.deepcopy(p)
        other[1]['origin_height_m'] += 5
        self.assertIsNone(roofs.build(other, {}, None))

if __name__ == '__main__':
    unittest.main()

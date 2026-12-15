import unittest
from unittest.mock import patch
from types import SimpleNamespace
import numpy as np
import woodhouse_roofs as w


def roof():
    return dict(name=w.ROOF, key='5_27/b/36', transform=[-.076,-1.187,.977,-.063,1375.,7133.1],
                origin_height_m=6.66, local_bounds_m=[-4.34,-3.95,-.19,3.19,3.97,2.62],
                vertical_bounds_m=[6.47,9.28], sections=[{'segments': [[1371.85,7135.61,1371.85,7135.61]]}])


def floor():
    return dict(name=w.FLOOR, key='5_27/b/34', transform=[-.058,-.904,.904,-.058,1375.74,7133.74], origin_height_m=2.46)


class Field:
    def sample(self, x, z, *, raw=False):
        return np.full(np.shape(x), 9.3 if raw else 2.1)


class RoofTests(unittest.TestCase):
    def test_restores_measured_roof_and_six_open_posts(self):
        result = w.restore([roof(), floor()], {}, Field())
        self.assertIsNotNone(result)
        self.assertEqual(72, len(result['wall_0']))
        self.assertTrue(np.allclose([2.07, 9.28], [result['wall_0'][:,:,1].min(),result['roof_0'][:,:,1].max()], atol=.01))
        self.assertTrue(all(v.dtype == np.dtype('<f4') for v in result.values()))
        for faces in result.values():
            self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:,1]-faces[:,0],faces[:,2]-faces[:,0]),axis=1)>0))

    def test_existing_roof_is_clipped_and_low_roof_preserved(self):
        m = w.Mesh(roof())
        p = m.world([(-2.5, 1., -2.), (-1., 1., -2.), (-1., 1., 2.), (-2.5, 1., 2.)])
        existing = np.asarray([p[[0,1,2]],p[[0,2,3]]],dtype='<f4')
        out = w.restore([roof(),floor()], {'roof_0': existing}, Field())
        self.assertIsNotNone(out)
        from shapely.geometry import Polygon
        from shapely.ops import unary_union
        old = unary_union([Polygon(t[:,(0,2)]) for t in existing])
        added = unary_union([Polygon(t[:,(0,2)]) for t in out['roof_0']])
        self.assertLess(old.intersection(added).area, .01)
        low = existing.copy(); low[:,:,1] = .8
        uncut = w.restore([roof(),floor()], {'roof_0':low}, Field())
        self.assertEqual(8, len(uncut['roof_0']))

    def test_refuses_obstructions_and_unsupported_floor(self):
        obstruction = np.array([[[1371.8,3,7135.5],[1372.,4,7135.5],[1371.9,5,7135.7]]],dtype='<f4')
        self.assertIsNone(w.restore([roof(),floor()], {'wall_0':obstruction}, Field()))
        f=floor(); f['origin_height_m']=0
        self.assertIsNone(w.restore([roof(),f], {}, Field()))

    def test_collect_refuses_mixed_or_missing_floor(self):
        r=roof(); f=floor()
        records=[r,f]+[dict(name=w.BEAM,key=f'b{i}',transform=[1,0,0,1,1375+i*.01,7133],origin_height_m=4) for i in range(12)]+[dict(name=w.FENCE,key=f'p{i}',transform=[1,0,0,1,1375+i*.01,7133],origin_height_m=1) for i in range(4)]
        raw={'instances': [(p['key'], [str(i), *p['transform'], p['origin_height_m']]) for i,p in enumerate(records)], 'families': [[r['key']]]}
        snap=SimpleNamespace(slug='rondo',jobs={'5_27':raw},models={str(i):{'name':p['name']} for i,p in enumerate(records)})
        with patch.object(w, 'instance_record', side_effect=lambda row, model, key: next(p for p in records if p['key']==key)):
            self.assertEqual(1,len(list(w.collect(snap))))
            raw['families']=[[r['key'], 'another_roof']]
            records.append(dict(r, key='another_roof'))
            raw['instances'].append(('another_roof',raw['instances'][0][1]))
            self.assertEqual([],list(w.collect(snap)))

if __name__ == '__main__': unittest.main()

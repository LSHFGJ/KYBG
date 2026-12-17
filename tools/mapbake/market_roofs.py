"""Restore surveyed Taego commercial roof surfaces, retaining source openings."""
from collections import Counter

import numpy as np
import shapely
from shapely.geometry import LineString, Point, Polygon, box
from shapely.ops import polygonize, unary_union
from forms import Mesh

BODY = 'SM_Tiger_HS_Commercial_02'
TRIM = 'SM_Tiger_HS_Roof_trim_A_'
FRONT = 'store-front_roof'
COUNTS = Counter({BODY: 1, TRIM+'01': 19, TRIM+'03': 6, FRONT: 1})
LOCATIONS = {
    TRIM+'01': [(-2.37,-6.44),(-.29,-1.02),(-5.56,-6.4),(-19.14,-3.08),
        (-8.85,-6.4),(-12.12,-6.4),(-15.4,-6.4),(-18.68,-6.41),
        (-1.79,-3.09),(-20.57,-1.07),(-18.45,-6.43),(-18.45,-6.39),
        (-19.08,-9.78),(-20.56,-11.81),(-2.39,-6.34),(-1.77,-9.77),
        (-.3,-11.75),(-1.74,-3.04),(-19.15,-3.04)],
    TRIM+'03': [(-2.23,-6.43),(1.15,1.05),(-18.6,-6.41),(-22.05,.95),
                (-22.,-13.87),(1.22,-13.79)],
    FRONT: [(-11.78,-12.4)],
}
ORIENTATIONS = {
    TRIM+'01': [[.21,1.15,-.98,.18],[.51,.7,-.83,.54],[1.12,0,0,1],
        [-.5,.7,-.82,-.56],*[ [1.09,0,0,1] ]*4,[.51,.7,-.83,.52],
        [-.5,.68,-.82,-.58],[-.24,1.14,-.98,-.2],[-.23,-1.15,.98,-.2],
        [-.51,-.7,.79,-.61],[-.5,-.69,.79,-.61],[.22,-1.16,.98,.19],
        [.51,-.69,.82,.58],[.51,-.69,.82,.58],[0,-2.24,-1,0],[0,-2.24,-.82,0]],
    TRIM+'03': [[1,0,0,1.49],[.56,.77,-.91,.68],[-1,0,0,-1.49],
        [-.56,.77,-.91,-.68],[-.56,-.77,.91,-.68],[.56,-.77,.92,.67]],
    FRONT: [[0,1.12,-1.44,0]],
}
BOUNDS = [-22.22,-13.98,-3.,1.37,1.13,6.67]
SAFE_REGION = box(-20.,-12.,-.9,-.9)


def _transform(part):
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        raise ValueError('invalid transform')
    return t


def _placement(parts, body):
    t = _transform(body)
    basis = t[:4].reshape(2,2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.005) or np.linalg.det(basis) < .99:
        return False
    inverse = np.linalg.inv(basis)
    for name, expected in LOCATIONS.items():
        points = []
        for part in (p for p in parts if p['name'] == name):
            other = _transform(part)
            det = abs(np.linalg.det(other[:4].reshape(2,2)))
            if not .4 < det < 3:
                return False
            points.append(((other[4:] - t[4:]) @ inverse, other[:4].reshape(2,2) @ inverse))
        for xy, orientation in zip(expected, ORIENTATIONS[name]):
            distances = [np.linalg.norm(p - xy) for p, _ in points]
            i = int(np.argmin(distances))
            if distances[i] > .22 or not np.allclose(points[i][1].ravel(), orientation, atol=.04, rtol=0):
                return False
            points.pop(i)
    return True


def matches(slug, parts):
    if slug != 'taego' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        return _placement(parts, next(p for p in parts if p['name'] == BODY))
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _rings(body):
    t = _transform(body)
    inverse = np.linalg.inv(t[:4].reshape(2,2))
    rings = []
    for facet in body['roof_facets']:
        for ring in facet['outlines']:
            points = (np.asarray(ring, dtype=float) - t[4:]) @ inverse
            poly = Polygon(points)
            cells = list(polygonize(unary_union(LineString(points))))
            valid = shapely.make_valid(poly)
            rings.append((facet['shade'], poly, unary_union([valid, *cells])))
    return rings


def _source(body):
    rings = _rings(body)
    candidates = [i for i,(shade,p,_) in enumerate(rings)
                  if abs(shade-.81)<.01 and p.is_valid and 345 < p.area < 348]
    if len(candidates) != 1:
        return None
    index = candidates[0]
    base = rings[index][1]
    if not np.allclose(base.bounds, [-22.16,-13.81,1.29,1.07], atol=.04):
        return None
    cuts = [p.buffer(.12) for i,(_,_,p) in enumerate(rings) if i != index]
    return base.intersection(SAFE_REGION).difference(unary_union(cuts))


def _old_projection(old, mesh):
    inverse = np.linalg.inv(mesh.basis[np.ix_([0,2],[0,2])])
    polygons = []
    for name, faces in old.items():
        if not name.startswith('roof_'):
            continue
        points = (np.asarray(faces, dtype=float)[:,:,(0,2)] - mesh.origin[[0,2]]) @ inverse
        polygons.extend(Polygon(p) for p in points if Polygon(p).area > 1e-7)
    return unary_union(polygons).buffer(.02)


def _dsm_agrees(region, mesh, field):
    samples = []
    for x in np.arange(-19.,-1.,2.):
        for z in np.arange(-11.,-1.,2.):
            if region.contains(Point(x,z)):
                e, y, s = mesh.world([(x,6.67,z)])[0]
                samples.append(float(field.sample(e,s,raw=True)) - y)
    values = np.asarray(samples)
    return len(values) >= 20 and np.isfinite(values).all() and np.mean((values > -.35) & (values < .45)) >= .95


def _patch(mesh, region):
    for tri in shapely.constrained_delaunay_triangles(region).geoms:
        if tri.area < 1e-6:
            continue
        coords = list(tri.exterior.coords)[:3]
        if tri.exterior.is_ccw:
            coords.reverse()
        mesh.triangle([(x,6.67,z) for x,z in coords], role='roof')
    return mesh.faces('roof_0')


def build(parts, old, field):
    if not matches('taego', parts):
        return None
    try:
        body = next(p for p in parts if p['name'] == BODY)
        if not np.allclose(body['local_bounds_m'], BOUNDS, atol=.03, rtol=0):
            return None
        if not np.allclose(body['vertical_bounds_m'], [body['origin_height_m']-3, body['origin_height_m']+6.67], atol=.03):
            return None
        mesh = Mesh(body)
        region = _source(body)
        if region is None:
            return None
        region = region.difference(_old_projection(old, mesh))
        if region.area < 80 or not _dsm_agrees(region, mesh, field):
            return None
        faces = _patch(mesh, region)
        normal = np.linalg.norm(np.cross(faces[:,1]-faces[:,0], faces[:,2]-faces[:,0]), axis=1)
        faces = faces[normal > 0]
        if not len(faces):
            return None
        result = dict(old)
        result['roof_0'] = np.concatenate([old.get('roof_0', faces[:0]), faces]).astype('<f4')
        return result
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

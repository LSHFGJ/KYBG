"""Repair the roof of Miramar's City_Warehouse_04 from its placed panels."""
from collections import Counter
import numpy as np
from forms import Mesh

BODY = 'City_Warehouse_04'
GATE = BODY + '_Gate'
PANELS = {BODY + '_roof_panels_%02d' % n for n in range(1, 5)}
ALLOWED = PANELS | {BODY, GATE}
PROPS = {'TractorGunnyBag_cart', 'Desert_Forklift_01', 'WaterStorage_01', 'Tractor_T40'}
# The body roof facets run from x=-13.65 to 12.91, z=-24.94 to 24.94.
ROOF_EXTENT = (-13.65, 12.91, -24.94, 24.94)


def _valid_counts(counts):
    if not ALLOWED <= set(counts) or set(counts) - ALLOWED - PROPS or counts[BODY] != 1 or counts[GATE] < 1:
        return False
    return not any(counts[n] < 2 for n in PANELS)


def _valid_transforms(parts):
    for p in parts:
        t = np.asarray(p['transform'], dtype=float)
        if t.shape != (6,) or not np.isfinite(t).all():
            return False
        if abs(np.linalg.det(t[:4].reshape(2, 2))) < .8:
            return False
    return True


def matches(slug, parts):
    return (slug == 'miramar' and _valid_counts(Counter(p['name'] for p in parts))
            and _valid_transforms(parts))


def _fit(parts, body):
    t = np.asarray(body['transform'], dtype=float)
    matrix = t[:4].reshape(2, 2)
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.04):
        raise ValueError('unsupported body transform')
    panels = [p for p in parts if p['name'] in PANELS]
    x = np.array([(np.asarray(p['transform'][4:]) - t[4:]) @ np.linalg.inv(matrix)
                  for p in panels])[:, 0]
    y = np.array([p['origin_height_m'] for p in panels])
    return _fit_heights(x, y)


def _fit_heights(x, y):
    best = None
    for left in np.arange(-4., 0., .25):
        for right in np.arange(.25, 4.26, .25):
            design = np.column_stack((np.ones(len(x)), np.minimum(x-left, 0),
                                      np.maximum(x-right, 0)))
            coef = np.linalg.lstsq(design, y, rcond=None)[0]
            error = np.mean((design @ coef-y)**2)
            if best is None or error < best[0]:
                best = (error, left, right, coef)
    error, left, right, coef = best
    if error > .12 or not (.05 < coef[1] < .6 and -.6 < coef[2] < -.05):
        raise ValueError('inconsistent roof panel heights')
    return left, right, coef


def _clip(poly, height):
    result = []
    for a, b in zip(poly, poly[1:] + poly[:1]):
        da, db = height(a)-a[1], height(b)-b[1]
        if da >= 0:
            result.append(a)
        if (da < 0) != (db < 0):
            result.append(a + (b-a) * (da / (da-db)))
    return result


def _outside(coords):
    x0, x1, z0, z1 = ROOF_EXTENT
    return (coords[:, 0].min() < x0-.2 or coords[:, 0].max() > x1+.2 or
            coords[:, 1].min() < z0-.2 or coords[:, 1].max() > z1+.2)


def _wall(faces, body, planes):
    t = np.asarray(body['transform'], dtype=float)
    inverse = np.linalg.inv(t[:4].reshape(2, 2))
    def local(p):
        return (p[[0, 2]]-t[4:]) @ inverse
    result = []
    for triangle in faces:
        coords = np.array([local(p) for p in triangle])
        if _outside(coords):
            result.append(triangle)
            continue
        poly = [p.astype(float) for p in triangle]
        for slope, intercept in planes:
            if poly:
                poly = _clip(poly, lambda p: slope*local(p)[0]+intercept)
        for i in range(1, len(poly)-1):
            result.append([poly[0], poly[i], poly[i+1]])
    return np.asarray(result, dtype='<f4').reshape(-1, 3, 3)


def _valid(faces):
    faces = np.asarray(faces, dtype='<f4').reshape(-1, 3, 3)
    area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                   faces[:, 2]-faces[:, 0]), axis=1)
    return faces[area > 1e-6]


def _prop_limit(parts, planes):
    props = [p for p in parts if p['name'] in PROPS]
    if not props:
        return None
    top = max(p['vertical_bounds_m'][1] for p in props) + 1
    floor = min(s*x+b for s, b in planes for x in ROOF_EXTENT[:2])
    if not np.isfinite(top) or top >= floor - 1:
        raise ValueError('prop too close to roof')
    return top


def _mixed_wall(faces, body, planes, *, limit):
    low = faces[:, :, 1].max(axis=1) <= limit
    return np.concatenate((faces[low], _valid(_wall(faces[~low], body, planes))))


def _body(parts, old):
    if not matches('miramar', parts):
        raise ValueError('unsupported warehouse group')
    if not _has_layer(old, 'roof_'):
        raise ValueError('missing original roof')
    if not _has_layer(old, 'wall_'):
        raise ValueError('missing original walls')
    body = next(p for p in parts if p['name'] == BODY)
    if not np.allclose(body['local_bounds_m'], [-22.93, -25.31, -3.15, 12.91, 25.31, 12.72], atol=.05):
        raise ValueError('unsupported warehouse dimensions')
    return body


def _has_layer(old, prefix):
    return any(k.startswith(prefix) and len(v) for k, v in old.items())


def _roof(body, planes, *, left, right):
    x0, x1, z0, z1 = ROOF_EXTENT
    mesh = Mesh(body)
    def height(x):
        return min(s*x+b for s, b in planes) - body['origin_height_m']
    for a, b in zip((x0, left, right), (left, right, x1)):
        mesh.panel([(a, height(a), z0), (b, height(b), z0),
                    (b, height(b), z1), (a, height(a), z1)], .08)
    return _valid(mesh.faces('roof_0'))


def _layer(name, faces, body, *, planes, limit):
    if limit is not None:
        if name.startswith('wall_'):
            return _mixed_wall(faces, body, planes, limit=limit)
        return faces
    if name.startswith('wall_'):
        faces = _wall(faces, body, planes)
    return _valid(faces)


def _check_roof(old, limit):
    if limit is None:
        return
    for name, faces in old.items():
        if name.startswith('roof_') and len(faces) and np.min(faces[:, :, 1]) <= limit:
            raise ValueError('roof overlaps prop height')


def build(parts, old):
    body = _body(parts, old)
    left, right, (ridge, rising, falling) = _fit(parts, body)
    planes = [(rising, ridge-rising*left), (0., ridge), (falling, ridge-falling*right)]
    limit = _prop_limit(parts, planes)
    _check_roof(old, limit)
    result = {k: _layer(k, v, body, planes=planes, limit=limit)
              for k, v in old.items() if not k.startswith('roof_')}
    result['roof_0'] = _roof(body, planes, left=left, right=right)
    return {k: v for k, v in result.items() if len(v)}

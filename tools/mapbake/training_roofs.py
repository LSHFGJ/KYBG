"""Restore surveyed warehouse roof rails when the entire old group is absent."""
from collections import Counter

import numpy as np
import shapely
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
from forms import Mesh

PREFIX = 'SM_DES_Bootcamp_Warehouse_Roof_Modul_'
BEAM = PREFIX + '04'
COUNTS = Counter({PREFIX + '01': 4, PREFIX + '02': 8, PREFIX + '03': 4,
                  BEAM: 5, PREFIX + '05': 6, 'BM_DES_Dock_Roof': 6})
BOUNDS = [-.15, 0, -.11, .15, 48.12, .11]


def _rails(parts):
    rails = [p for p in parts if p['name'] == BEAM]
    transforms = np.asarray([p['transform'] for p in rails], dtype=float)
    if transforms.shape != (5, 6) or not np.isfinite(transforms).all():
        return None
    basis = transforms[0, :4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.005):
        return None
    if not np.allclose(transforms[:, :4], transforms[0, :4], atol=.005):
        return None
    local = (transforms[:, 4:] - transforms[0, 4:]) @ np.linalg.inv(basis)
    xs = np.sort(local[:, 0])
    if not np.allclose(np.diff(xs), [2.94, 5.84, 5.84, 2.94], atol=.12):
        return None
    if np.ptp(local[:, 1]) > .12:
        return None
    if not np.allclose(np.sort(transforms[:, 4]), [3265.31, 3268.25, 3274.09, 3279.93, 3282.87], atol=.03, rtol=0):
        return None
    if not np.allclose(transforms[:, 5], 3443.85, atol=.03, rtol=0):
        return None
    if not np.allclose(basis, np.eye(2), atol=.005):
        return None
    return rails


def matches(slug, parts):
    if slug != 'sanhok' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        return _rails(parts) is not None
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _survey(field):
    for x in (3265, 3274, 3283):
        for z in (3460, 3476):
            height = field.sample(x, z, raw=True)
            if not np.isfinite(height) or not 8.5 <= height <= 10.0:
                return False
    return True


def _triangle(mesh, tri):
    points = []
    for x, z in list(tri.exterior.coords)[:3]:
        y = 9.25 - .1 * abs(x - 3274.09)
        points.append((x-mesh.origin[0], y-mesh.origin[1], z-mesh.origin[2]))
    mesh.triangle(points, role='roof')


def _patch(mesh, ring, supports):
    poly = Polygon(ring)
    if not poly.is_valid or not .01 < poly.area < 25:
        raise ValueError('invalid roof patch')
    if poly.intersection(supports).area < .02:
        return
    for tri in shapely.constrained_delaunay_triangles(poly).geoms:
        _triangle(mesh, tri)


def _part_patches(mesh, part, supports):
    for facet in part['roof_facets']:
        for ring in facet['outlines']:
            _patch(mesh, ring, supports)


def _patches(mesh, parts, rails):
    supports = unary_union([
        LineString([(p['transform'][4], 3443.85),
                    (p['transform'][4], 3491.97)]).buffer(.15, cap_style='flat')
        for p in rails
    ])
    for part in parts:
        if part['name'] == 'BM_DES_Dock_Roof':
            _part_patches(mesh, part, supports)


def _supports(mesh):
    # Both cross frames meet wall segments measured in the current tile.
    for z in (3452.1, 3484.15):
        local_z = z - mesh.origin[2]
        for x in (3262.34, 3285.99):
            local_x = x - mesh.origin[0]
            y = 9.28 - .1 * abs(x - 3274.09)
            mesh.beam((local_x, 3.5-mesh.origin[1], local_z),
                      (local_x, y-mesh.origin[1], local_z), .2)
            mesh.beam((local_x, y-mesh.origin[1], local_z),
                      (3274.09-mesh.origin[0], 9.28-mesh.origin[1], local_z), .2)


def build(parts, old, field):
    if not matches('sanhok', parts) or any(len(v) for k, v in old.items() if k.startswith('roof_')):
        return None
    try:
        rails = _rails(parts)
        heights = np.array([p['origin_height_m'] for p in rails])
        if not np.isfinite(heights).all() or np.ptp(heights) > 1.1:
            return None
        if any(not np.allclose(p['local_bounds_m'], BOUNDS, atol=.02) for p in rails):
            return None
        if not _survey(field):
            return None
        mesh = Mesh(rails[0])
        for part in rails:
            rail = Mesh(part)
            rail.box((-.15, -.11, 0), (.15, .11, 48.12), role='roof')
            mesh.layers['roof_0'].append(rail.faces('roof_0'))
        _patches(mesh, parts, rails)
        _supports(mesh)
        result = dict(old)
        for layer in ('wall_0', 'roof_0'):
            added = mesh.faces(layer)
            result[layer] = np.concatenate((old.get(layer, added[:0]), added)).astype('<f4')
        return result
    except (KeyError, TypeError, ValueError):
        return None

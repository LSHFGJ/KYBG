"""Limit machine-derived upper slabs in a verified Vikendi lumber yard."""
from collections import Counter
from hashlib import sha256

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
from shapely.validation import make_valid

from forms import prism

BODY = 'SM_VK_LumberYard_Warehouse_01'
MACHINE = 'SM_VK_SawMillMachine_02'
STACK = 'SM_DO_CoveredWoodStack'
SIDES = {f'SM_VK_LumberYard_Platform_Base_Side_0{i}': n
         for i, n in ((1, 3), (2, 10), (3, 2))}
BODY_BOUNDS = [-12.91, -24.58, -2.18, 20.46, 24.58, 12.92]
MACHINE_BOUNDS = [-4.03, -4.69, -.01, 3.87, 4.69, 8.43]
RELATIVE = [0, .4, -.4, 0, -3.93, -16.69, -.01]
TOL = .05
# Centimetre-quantized local rings from the independently verified 10_17/b/18.
BODY_RINGS_HASH = '8e2dcb6615dfc87fb3f3c5b4b226738a20f96869b6407498ebed6fa176b880a5'
MAX_COLLAPSED_EDGE_M = .2


def matches(slug, parts):
    if slug != 'vikendi':
        return False
    counts = Counter(p.get('name') for p in parts)
    if counts.pop(STACK, 0) not in (0, 1):
        return False
    if counts != Counter({BODY: 1, MACHINE: 1, **SIDES}):
        return False
    try:
        return _matches_placement(parts)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _matches_placement(parts):
    body = next(p for p in parts if p['name'] == BODY)
    machine = next(p for p in parts if p['name'] == MACHINE)
    t = np.asarray(body['transform'], dtype=float)
    m = np.asarray(machine['transform'], dtype=float)
    if t.shape != (6,) or m.shape != (6,) or not np.isfinite([*t, *m]).all():
        return False
    matrix = t[:4].reshape(2, 2)
    if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.002):
        return False
    inv = np.linalg.inv(matrix)
    relative = np.r_[(m[:4].reshape(2, 2) @ inv).ravel(),
                     (m[4:] - t[4:]) @ inv,
                     machine['origin_height_m'] - body['origin_height_m']]
    return bool(np.allclose(relative, RELATIVE, atol=TOL, rtol=0))


def _outline(part):
    polys = [Polygon(ring) for ring in part['outlines']]
    if not polys or any(not p.is_valid or p.area <= 0 for p in polys):
        raise ValueError('invalid source outline')
    return unary_union(polys)


def _matches_reference_rings(part):
    t = np.asarray(part['transform'], dtype=float)
    inverse = np.linalg.inv(t[:4].reshape(2, 2))
    digest = sha256()
    for ring in part['outlines']:
        local = (np.asarray(ring, dtype=float) - t[4:]) @ inverse * 100
        if local.ndim != 2 or local.shape[1] != 2 or not np.isfinite(local).all():
            return False
        rounded = np.rint(local)
        if np.max(np.abs(local - rounded), initial=0) > 1e-6:
            return False
        digest.update(len(ring).to_bytes(4, 'little'))
        digest.update(rounded.astype('<i4').tobytes())
    return digest.hexdigest() == BODY_RINGS_HASH


def _repair_pieces(fixed):
    pieces = list(fixed.geoms) if fixed.geom_type == 'GeometryCollection' else [fixed]
    areas = [p for p in pieces if p.geom_type == 'Polygon']
    remnants = [p for p in pieces if p.geom_type != 'Polygon']
    if len(areas) != 1 or sum(p.length for p in remnants) > MAX_COLLAPSED_EDGE_M:
        raise ValueError('unexpected reference repair')
    return areas[0]


def _repair_reference_ring(poly):
    repaired = _repair_pieces(make_valid(poly))
    if not repaired.is_valid or abs(repaired.area - poly.area) > 1e-5:
        raise ValueError('unexpected repaired area')
    return repaired


def _body_outline(part):
    try:
        return _outline(part)
    except ValueError:
        if not _matches_reference_rings(part):
            raise
    polys = [Polygon(ring) for ring in part['outlines']]
    if polys[0].is_valid or any(not p.is_valid or p.area <= 0 for p in polys[1:]):
        raise ValueError('unexpected invalid reference rings')
    return unary_union([_repair_reference_ring(polys[0]), *polys[1:]])


def _validate(body, machine):
    for part, bounds, levels in ((body, BODY_BOUNDS, [0]),
                                  (machine, MACHINE_BOUNDS, [.1, 4.2, 6.45])):
        if not np.allclose(part['local_bounds_m'], bounds, atol=.02, rtol=0):
            raise ValueError('unexpected bounds')
        cuts = sorted(s['height_m'] - part['origin_height_m'] for s in part['sections'])
        if len(cuts) != len(levels) or not np.allclose(cuts, levels, atol=.02, rtol=0):
            raise ValueError('unexpected source cuts')
    shell, prop = _body_outline(body), _outline(machine)
    if not 1320 < shell.area < 1335 or not 9 < prop.area < 12:
        raise ValueError('unexpected outline area')
    return shell, prop


def _trim(faces, shell, prop):
    low, top = _slab_heights(faces)
    shape = _top_shape(faces, top)
    if shape.symmetric_difference(shell).area > 2:
        raise ValueError('slab contains unexpected geometry')
    kept = shape.intersection(prop)
    if not kept.is_valid or kept.area < 1 or kept.area > 12:
        raise ValueError('unexpected machine intersection')
    return prism(kept, bottom=low, top=top)


def _slab_heights(faces):
    if not isinstance(faces, np.ndarray) or faces.ndim != 3 or faces.shape[1:] != (3, 3):
        raise ValueError('invalid faces')
    if not faces.size or not np.isfinite(faces).all():
        raise ValueError('empty or invalid faces')
    low, top = float(faces[:, :, 1].min()), float(faces[:, :, 1].max())
    if abs(top - low - .22) > .01:
        raise ValueError('unexpected slab thickness')
    return low, top


def _top_shape(faces, top):
    triangles = faces[np.all(abs(faces[:, :, 1] - top) < .002, axis=1)]
    polys = [Polygon(t[:, [0, 2]]) for t in triangles]
    return unary_union([p for p in polys if p.is_valid and p.area > .00001])


def _slab_level(name, faces, origin):
    if not name.startswith('slab_') or not isinstance(faces, np.ndarray) or not faces.size:
        return None
    top = float(np.max(faces[:, :, 1]))
    return next((h for h in (4.2, 6.45) if abs(top - origin - h) < TOL), None)


def _replace_slabs(old, machine, shapes):
    result, seen = dict(old), set()
    for name, faces in old.items():
        level = _slab_level(name, faces, machine['origin_height_m'])
        if level is None:
            continue
        if level in seen:
            raise ValueError('duplicate slab')
        seen.add(level)
        result[name] = _trim(faces, *shapes)
    return result if seen == {4.2, 6.45} else None


def build(parts, old, field):
    if not matches('vikendi', parts) or not isinstance(old, dict):
        return None
    try:
        body = next(p for p in parts if p['name'] == BODY)
        machine = next(p for p in parts if p['name'] == MACHINE)
        shapes = _validate(body, machine)
        return _replace_slabs(old, machine, shapes)
    except (KeyError, TypeError, ValueError, IndexError, StopIteration):
        return None

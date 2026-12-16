"""Recover the low residential roof in a reviewed Miramar city row."""
from collections import Counter

import numpy as np
from engine.roofs import build_roofs
from shapely.geometry import Polygon
from shapely.ops import unary_union

BODY = 'SM_MIR_City_Residential_06_1S'
HIGH = 'City_Residential_06_2S_1F_EXT_new'
END = 'City_Residential_04_1S_1F_EXT_New'
NAMES = Counter([BODY, HIGH, END, 'City_Residential_04_1S_1F_INT',
                 'City_Residential_06_2S_1F_INT', 'City_Residential_06_2S_2F_EXT_new',
                 'City_Residential_06_2S_2F_INT', 'City_Residential_06_2S_RF_new'])
BODY_BOUNDS = [-6, -10.5, -3, 6, 11.5, 4.2]


def _part_in_layout(part, anchor, basis):
    other = np.asarray(part['transform'], dtype=float)
    if other.shape != (6,) or not np.isfinite(other).all():
        return False
    if not np.allclose(other[:4], anchor[:4], atol=.002, rtol=0):
        return False
    offset = (other[4:] - anchor[4:]) @ np.linalg.inv(basis)
    name = part['name']
    target = [0, 0] if name == BODY else ([18.55, 3.74] if '04_1S' in name else [9.3, .81])
    return bool(np.allclose(offset, target, atol=.12, rtol=0))


def _layout(parts):
    body = next(p for p in parts if p['name'] == BODY)
    t = np.asarray(body['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return False
    basis = t[:4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.005, rtol=0):
        return False
    return all(_part_in_layout(part, t, basis) for part in parts)


def matches(slug, parts):
    if slug != 'miramar':
        return False
    try:
        return Counter(p['name'] for p in parts) == NAMES and _layout(parts)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _source_roof(body):
    if not np.allclose(body['local_bounds_m'], BODY_BOUNDS, atol=.02, rtol=0):
        return None
    points = np.concatenate([np.asarray(r) for r in body['outlines']])
    low, high = points.min(axis=0) - 1, points.max(axis=0) + 1
    data = {'instances': [body], 'bounds_m': [*low, *high]}
    nodes = build_roofs(data, groups=[{'id': 'low', 'parts': [body]}])['nodes']
    if len(nodes) != 1 or nodes[0]['meta']['shape'] != 'flat':
        return None
    mesh = nodes[0]['mesh']
    faces = np.asarray(mesh.positions)[mesh.indices].reshape(-1, 3, 3).astype('<f4')
    height = float(body['origin_height_m'])
    if not len(faces) or not np.isfinite(faces).all():
        return None
    if not np.allclose([faces[:, :, 1].min(), faces[:, :, 1].max()],
                       [height + 3.9, height + 4.22], atol=.04, rtol=0):
        return None
    return faces


def _clear_high_body(parts, faces):
    high = next(p for p in parts if p['name'] == 'City_Residential_06_2S_2F_EXT_new')
    footprint = unary_union([Polygon(r) for r in high['outlines']])
    roof = unary_union([Polygon(face[:, (0, 2)]) for face in faces])
    return footprint.is_valid and roof.is_valid and footprint.intersection(roof).area < .05


def _same_height(parts, body):
    height = float(body['origin_height_m'])
    return not any(abs(float(p['origin_height_m']) - height) > .1 for p in parts)


def build(parts, old, field):
    if not matches('miramar', parts) or 'roof_0' in old or 'roof_1' not in old:
        return None
    try:
        body = next(p for p in parts if p['name'] == BODY)
        if not _same_height(parts, body):
            return None
        faces = _source_roof(body)
        if faces is None or not _clear_high_body(parts, faces):
            return None
        return {**old, 'roof_0': faces}
    except (KeyError, TypeError, ValueError, StopIteration, np.linalg.LinAlgError):
        return None

"""Recover the roof profile of the six Erangel prison sheds."""
from collections import Counter

import numpy as np

from forms import Mesh
from pitched import _clean, _clip

BODY = 'SM_BaltIc_Prison_WareHouse01'
BED = 'SM_Baltic_Prison_Cell_Bed_01'
SHEETS = {f'SM_Baltic_Roof_Sheet_{i:02d}': n
          for i, n in ((1, 22), (2, 24), (3, 20))}
COUNTS = Counter({BODY: 1, BED: 7, **SHEETS})
BOUNDS = [-13, -5.67, -4, 13, 5.64, 5.31]
RMS_LIMIT = .15
RIDGE_STEP = .01


def _transform(part):
    value = np.asarray(part['transform'], dtype=float)
    if value.shape != (6,) or not np.isfinite(value).all():
        raise ValueError('invalid transform')
    return value


def _positions(parts, name, base):
    matrix = base[:4].reshape(2, 2)
    return np.array([(_transform(p)[4:] - base[4:]) @ matrix.T
                     for p in parts if p['name'] in name])


def _layout_valid(parts, base):
    sheets = _positions(parts, SHEETS, base)
    beds = _positions(parts, {BED}, base)
    return bool(np.all(np.abs(sheets) < [13.5, 5.2])
                and np.all(np.abs(beds) < [13, 5.7])
                and np.all(np.ptp(sheets, axis=0) > [23, 9]))


def matches(slug, parts):
    if slug != 'erangel' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        base = _transform(next(p for p in parts if p['name'] == BODY))
        matrix = base[:4].reshape(2, 2)
        if not np.allclose(matrix @ matrix.T, np.eye(2), atol=.002):
            return False
        if not .998 < np.linalg.det(matrix) < 1.002:
            return False
        return _layout_valid(parts, base)
    except (KeyError, TypeError, ValueError):
        return False


def _best_fit(data):
    best = None
    for axis in (0, 1):
        for ridge in np.arange(-5., 5. + RIDGE_STEP / 2, RIDGE_STEP):
            coord = data[:, axis] - ridge
            if min(np.sum(coord < -.4), np.sum(coord > .4)) < 6:
                continue
            design = np.column_stack((np.ones(len(data)), -np.abs(coord)))
            peak, slope = np.linalg.lstsq(design, data[:, 2], rcond=None)[0]
            rms = np.sqrt(np.mean((design @ [peak, slope] - data[:, 2]) ** 2))
            if best is None or rms < best[0]:
                best = (rms, axis, ridge, peak, slope)
    return best


def _fit(parts, body):
    base = _transform(body)
    inverse = np.linalg.inv(base[:4].reshape(2, 2))
    data = [(*((_transform(p)[4:] - base[4:]) @ inverse),
             float(p['origin_height_m']) - float(body['origin_height_m']))
            for p in parts if p['name'] in SHEETS]
    data = np.asarray(data)
    if not np.isfinite(data).all():
        return None
    best = _best_fit(data)
    if best is None:
        return None
    rms, axis, ridge, peak, slope = best
    if rms > RMS_LIMIT or axis != 1 or not (.1 < slope < .3):
        return None
    if not (-2 < ridge < -1 and 5.2 < peak < 5.5):
        return None
    return ridge, peak, slope


def _roof_valid(roof, mesh):
    if roof.ndim != 3 or roof.shape[1:] != (3, 3) or not len(roof):
        return False
    local = (roof.reshape(-1, 3) - mesh.origin) @ np.linalg.inv(mesh.basis)
    if not np.isfinite(local).all():
        return False
    low, high = local.min(axis=0), local.max(axis=0)
    return bool(np.allclose(low[[0, 2]], [-13, -5.67], atol=.08)
                and np.allclose(high[[0, 2]], [13, 5.64], atol=.08)
                and 4.9 < low[1] < 5.1 and 5.2 < high[1] < 5.4)


def _cap(roof, mesh, fit):
    ridge, peak, slope = fit
    roof = roof.astype(float)
    normal = np.linalg.inv(mesh.basis)[:, 2]
    across = (roof - mesh.origin) @ normal - ridge
    result = []
    top = float(roof[:, :, 1].max())
    for sign in (-1, 1):
        faces = _clip(roof, sign * across)
        distance = (faces - mesh.origin) @ normal - ridge
        faces[:, :, 1] += mesh.origin[1] + peak - top - slope * np.abs(distance)
        result.append(faces)
    return _clean(np.concatenate(result))


def _walls(faces, mesh, fit):
    ridge, peak, slope = fit
    faces = faces.astype(float)
    normal = np.linalg.inv(mesh.basis)[:, 2]
    for sign in (-1, 1):
        across = (faces - mesh.origin) @ normal - ridge
        distance = mesh.origin[1] + peak - slope * sign * across - faces[:, :, 1]
        faces = _clip(faces, distance)
    return _clean(faces)


def build(parts, old, field):
    if not matches('erangel', parts):
        return None
    try:
        body = next(p for p in parts if p['name'] == BODY)
        if not np.allclose(body['local_bounds_m'], BOUNDS, atol=.03):
            return None
        mesh = Mesh(body)
        fit = _fit(parts, body)
        roof = np.asarray(old['roof_0'])
        if fit is None or not _roof_valid(roof, mesh):
            return None
        result = dict(old)
        result['roof_0'] = _cap(roof, mesh, fit)
        for layer, faces in old.items():
            if layer.startswith('wall_'):
                result[layer] = _walls(faces, mesh, fit)
        return result
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

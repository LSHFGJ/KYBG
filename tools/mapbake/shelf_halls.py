"""Remove full floor plates generated from warehouse shelf section heights."""
from collections import Counter
import numpy as np

BODY = 'Kiki_Warehouse_03'
SHELVES = {'Kiki_StoreShelves_05', 'Kiki_StoreShelves_06'}
KNOWN = SHELVES | {BODY, 'SM_Forklift', 'SM_Forklift_Extended',
                   'Kiki_BC_Rural_01_ConcretePatio', 'SM_Kiki_Warehouse_03_RoofPipe_A'}
BODY_BOUNDS = (-12.54, -23.8, -3.5, 12.54, 23.8, 10.75)
THICKNESS = .22
HEIGHT_TOLERANCE = .05


def matches(slug, parts):
    if slug != 'deston':
        return False
    counts = Counter(p['name'] for p in parts)
    if counts[BODY] != 1 or not SHELVES.issubset(counts) or not set(counts) <= KNOWN:
        return False
    for part in parts:
        transform = np.asarray(part['transform'], dtype=float)
        if transform.shape != (6,) or not np.isfinite(transform).all():
            return False
        if abs(np.linalg.det(transform[:4].reshape(2, 2))) < .8:
            return False
    return True


def _heights(parts):
    shelf_heights = [float(section['height_m']) for p in parts if p['name'] in SHELVES
                     for section in p['sections']]
    other_heights = [float(section['height_m']) for p in parts
                     if p['name'] in {BODY, 'Kiki_BC_Rural_01_ConcretePatio'}
                     for section in p['sections']]
    return sorted({h for h in shelf_heights if all(abs(h-other) > .5 for other in other_heights)})


def _remove_plate(faces, height, expected_area):
    ys = faces[:, :, 1]
    in_plate = ((ys.min(axis=1) >= height-THICKNESS-HEIGHT_TOLERANCE) &
                (ys.max(axis=1) <= height+HEIGHT_TOLERANCE))
    tops = faces[in_plate & (np.abs(ys-height).max(axis=1) <= HEIGHT_TOLERANCE)]
    cross = np.cross(tops[:, 1]-tops[:, 0], tops[:, 2]-tops[:, 0])
    area = np.abs(cross[:, 1]).sum() / 2
    if not .65*expected_area <= area <= 1.3*expected_area:
        return faces
    return faces[~in_plate]


def build(parts, old):
    if not matches('deston', parts):
        raise ValueError('unsupported warehouse group')
    body = next(p for p in parts if p['name'] == BODY)
    if not np.allclose(body['local_bounds_m'], BODY_BOUNDS, atol=.05):
        raise ValueError('unsupported warehouse dimensions')
    transform = np.asarray(body['transform'], dtype=float)
    determinant = abs(np.linalg.det(transform[:4].reshape(2, 2)))
    area = (BODY_BOUNDS[3]-BODY_BOUNDS[0]) * (BODY_BOUNDS[4]-BODY_BOUNDS[1]) * determinant
    heights = _heights(parts)
    result = {}
    for name, faces in old.items():
        cleaned = faces
        if name.startswith('slab_'):
            for height in heights:
                cleaned = _remove_plate(cleaned, height, area)
        if len(cleaned):
            result[name] = cleaned
    return result

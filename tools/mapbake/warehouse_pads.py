"""Keep surveyed Sanhok ground floors visible when the replay hides roofs."""
from collections import Counter

import numpy as np
from shapely import contains_xy, polygons, union_all
from shapely.geometry import Polygon

FLOOR = 'SM_Des_Bootcamp_Warehouse_Floor_01'
WALL = 'SM_DES_Broken_Wall_Concrete_'
BOUNDS = [-13., -25.26, -5.41, 13., 25.26, .5]
WALL_COUNTS = ((4, 1, 8, 3, 6), (5, 1, 10, 5, 9))
LAYOUTS = [Counter({FLOOR: 1} | {f'{WALL}{i:02}': n for i, n in enumerate(row, 1)})
           for row in WALL_COUNTS]


def matches(slug, parts):
    return slug == 'sanhok' and Counter(p['name'] for p in parts) in LAYOUTS


def _cap(faces, outline, height):
    # Validate the horizontal face and retain its original fascia, winding
    # and triangulation. No walls, stairs or upper roofs are reconstructed.
    upper = height + .02
    inside = contains_xy(outline.buffer(.1), faces[:, :, 0], faces[:, :, 2])
    mask = inside.all(axis=1) & (abs(faces[:, :, 1].max(axis=1) - upper) < .01)
    mask &= faces[:, :, 1].min(axis=1) >= upper - .33
    flat = mask & (abs(faces[:, :, 1].min(axis=1) - upper) < .01)
    if not flat.any():
        return None
    cover = union_all(polygons(faces[flat, :, ::2]))
    if cover.symmetric_difference(outline).area > .01 * outline.area:
        return None
    return mask


def _candidate(floor, layers):
    if len(floor['outlines']) != 1 or not np.allclose(floor['local_bounds_m'], BOUNDS, atol=.01):
        return None
    outline = Polygon(floor['outlines'][0])
    if not outline.is_valid or not 1310 < outline.area < 1320:
        return None
    hits = []
    for name, faces in layers.items():
        if name.startswith('roof_'):
            mask = _cap(faces, outline, floor['vertical_bounds_m'][1])
            if mask is not None:
                hits.append((name, mask))
    return hits[0] if len(hits) == 1 else None


def relabel(parts, layers):
    result = layers
    for part in parts:
        if part['name'] != FLOOR:
            continue
        found = _candidate(part, result)
        if not found:
            continue
        name, mask = found
        faces = result[name]
        result = dict(result)
        result['slab_0'] = np.concatenate((result.get('slab_0', faces[:0]), faces[mask]))
        if mask.all():
            result.pop(name)
        else:
            result[name] = faces[~mask]
    return result


def build(parts, old, field):
    return relabel(parts, old) if matches('sanhok', parts) else None

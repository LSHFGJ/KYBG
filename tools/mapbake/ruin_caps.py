"""Trim unsupported portions of the Paramo mountain ruin's inferred cap."""
from collections import Counter

import numpy as np
from shapely.geometry import Polygon, box
from shapely.ops import unary_union

from forms import Mesh, prism


COUNTS = {'SM_Ruins_interior_wall_02': 16, 'SM_Chimera_Ruins_floor_Big': 14,
          'SM_Chimera_Ruins_floor_medium': 11, 'SM_Ruins_interior_wall_01': 8,
          'SM_Chimera_Ruins_floor_Small': 6, 'SM_Chimera_Ruins_corner_02': 4,
          'SM_Chimera_Ruins_wall_01': 4, 'SM_Chimera_Ruins_wall_B': 4,
          'SM_ruins_Top_corner': 4, 'SM_Ruins_house_triangle': 3,
          'SM_Ruins_house_wall_big': 3, 'SM_Chimera_Ruins_corner_01': 2}
ANCHORS = (('SM_Chimera_Ruins_corner_01', 1860.81, 1824.18),
           ('SM_Chimera_Ruins_floor_Small', 1842.76, 1837.93),
           ('SM_Ruins_house_triangle', 1861.26, 1864.18))
EXTENTS = {'SM_Chimera_Ruins_floor_Big': (1830.86, 1825.33, 1862.66, 1852.52),
           'SM_Chimera_Ruins_floor_Small': (1842.76, 1837.93, 1848.76, 1843.93),
           'SM_Chimera_Ruins_corner_02': (1845.56, 1840.98, 1851.41, 1846.83),
           'SM_Chimera_Ruins_wall_B': (1845.61, 1840.98, 1851.35, 1846.83),
           'SM_Ruins_house_triangle': (1835.88, 1832.58, 1861.26, 1864.18),
           'SM_Ruins_interior_wall_02': (1832.70, 1827.71, 1867.65, 1862.91)}
CAP_BOTTOM, CAP_TOP = -82.19, -81.87
GRID_M, CLEARANCE_M, SUPPORT_MARGIN_M = 1.0, 2.0, 1.0


def _anchor(parts, anchor):
    name, east, south = anchor
    found = [p for p in parts if p['name'] == name
             and abs(p['transform'][4] - east) < .1
             and abs(p['transform'][5] - south) < .1]
    return found[0] if len(found) == 1 else None


def _transforms_valid(transforms):
    if transforms.shape != (79, 6) or not np.isfinite(transforms).all():
        return False
    if np.any(transforms[:, 4] < 1827) or np.any(transforms[:, 4] > 1869):
        return False
    if np.any(transforms[:, 5] < 1819) or np.any(transforms[:, 5] > 1866):
        return False
    determinant = np.abs(np.linalg.det(transforms[:, :4].reshape(-1, 2, 2)))
    return not np.any((determinant < .4) | (determinant > 1.4))


def _extents_valid(parts):
    for name, expected in EXTENTS.items():
        xy = np.asarray([p['transform'][4:6] for p in parts if p['name'] == name])
        if not np.allclose([*xy.min(axis=0), *xy.max(axis=0)], expected, atol=.2):
            return False
    return True


def matches(slug, parts):
    if slug != 'paramo' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        transforms = np.asarray([p['transform'] for p in parts], dtype=float)
        if not _transforms_valid(transforms):
            return False
        if not _extents_valid(parts):
            return False
        return all(_anchor(parts, anchor) is not None for anchor in ANCHORS)
    except (KeyError, TypeError, ValueError):
        return False


def _source_valid(parts):
    corner, floor, triangle = (_anchor(parts, anchor) for anchor in ANCHORS)
    if any(p is None for p in (corner, floor, triangle)):
        return False
    for p, height, dimensions in ((corner, -93.69, (6.18, 6.19, 6.05)),
                                   (floor, -82.74, (6, 6, .4)),
                                   (triangle, -84.49, (5.11, 1.38, 2.82))):
        bounds = np.asarray(p.get('local_bounds_m'), dtype=float)
        if bounds.shape != (6,) or not np.allclose(bounds[3:] - bounds[:3], dimensions, atol=.1):
            return False
        if abs(p.get('origin_height_m', float('inf')) - height) > .05:
            return False
    return True


def _cap_heights_valid(cap):
    if cap.shape != (196, 3, 3) or not np.isfinite(cap).all():
        return False
    if not np.allclose([cap[:, :, 1].min(), cap[:, :, 1].max()],
                       [CAP_BOTTOM, CAP_TOP], atol=.04):
        return False
    heights = cap[:, :, 1]
    return bool(np.all((np.abs(heights - CAP_BOTTOM) < .04) | (np.abs(heights - CAP_TOP) < .04)))


def _cap_plan(cap):
    if not _cap_heights_valid(cap):
        return None
    flat = cap[np.all(np.abs(cap[:, :, 1] - CAP_TOP) < .04, axis=1)]
    polygons = [Polygon(face[:, (0, 2)]) for face in flat]
    plan = unary_union([poly for poly in polygons if poly.area > 1e-5])
    if plan.is_empty or not 1620 < plan.area < 1640:
        return None
    if not np.allclose(plan.bounds, (1827.39, 1814.36, 1867.75, 1865.54), atol=.15):
        return None
    return plan


def _support(parts):
    polygons = []
    for part in parts:
        if part['vertical_bounds_m'][1] < CAP_BOTTOM - 1:
            continue
        polygons.extend(Polygon(ring).buffer(0) for ring in part['outlines'] if len(ring) >= 4)
    return unary_union(polygons).buffer(SUPPORT_MARGIN_M)


def _grid_cells(plan, support):
    west, north, east, south = plan.bounds
    cells = [box(x, z, x + GRID_M, z + GRID_M)
             for x in range(int(np.floor(west)), int(np.ceil(east)))
             for z in range(int(np.floor(north)), int(np.ceil(south)))]
    return [cell for cell in cells if plan.intersects(cell) and not support.intersects(cell)]


def _cut_mask(plan, support, field):
    cells = _grid_cells(plan, support)
    offsets = ((0, 0), (0, 1), (1, 0), (1, 1), (.5, .5))
    xy = np.asarray([(c.bounds[0] + dx, c.bounds[1] + dz)
                     for c in cells for dx, dz in offsets])
    if not len(xy):
        return None
    raw = np.asarray(field.sample(xy[:, 0], xy[:, 1], raw=True), dtype=float)
    if raw.size != len(xy) or not np.isfinite(raw).all():
        return None
    low = (raw.reshape(-1, len(offsets)) < CAP_BOTTOM - CLEARANCE_M).all(axis=1)
    return unary_union([cell for cell, remove in zip(cells, low) if remove])


def build(parts, old, field):
    if not matches('paramo', parts) or 'roof_2' not in old:
        return None
    try:
        if not _source_valid(parts):
            return None
        plan = _cap_plan(np.asarray(old['roof_2']))
        if plan is None:
            return None
        mask = _cut_mask(plan, _support(parts), field)
        if mask is None or plan.intersection(mask).area < 100:
            return None
        remaining = plan.difference(mask)
        mesh = Mesh({'transform': [1, 0, 0, 1, 0, 0], 'origin_height_m': 0})
        mesh.layers['roof_2'].append(prism(remaining, bottom=CAP_BOTTOM, top=CAP_TOP))
        faces = mesh.faces('roof_2')
        if not len(faces):
            return None
        return {**old, 'roof_2': faces}
    except (KeyError, TypeError, ValueError, IndexError):
        return None

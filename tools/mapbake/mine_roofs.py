"""Split surveyed Miramar mine caps using source geometry and raw DSM."""

from collections import Counter

import numpy as np
from shapely import set_precision
from shapely.geometry import MultiPoint, Point, Polygon
from shapely.ops import unary_union

from forms import prism

BODY = 'SilverMBuilding_D_F02'
UPPER = 'SilverMBuilding_D_F03'
TOWER = 'SilverMBuilding_D_Tower'
CHIMNEY = 'SilverM_Chimney_a'
NAMES = Counter({'SilverMBuilding_D_Des': 1, 'SilverMBuilding_D_F01': 1,
                 BODY: 1, UPPER: 1, TOWER: 1, CHIMNEY: 1,
                 'SilverM_MetalBeam_a': 1, 'SilverM_MetalBeam_b': 4})
# Source outlines and heights in the F02 placement's local frame, in metres.
SOURCE = {BODY: ((-18.17, -12.48, 15.98, 8.66), 504., (-4., 12.56)),
          UPPER: ((-18.33, -12.73, 16.13, 6.39), 495., (10.37, 12.77)),
          TOWER: ((-40.52, -7.67, -12.71, 7.67), 312., (-7., 20.45)),
          CHIMNEY: ((7.03, -.81, 8.71, .82), 2.13, (12.18, 14.57))}
THICKNESS = .32


def _same_frame(chosen):
    anchor = np.asarray(chosen[BODY]['transform'], dtype=float)
    if anchor.shape != (6,) or not np.isfinite(anchor).all():
        return False
    axes = anchor[:4].reshape(2, 2)
    if not np.allclose(axes @ axes.T, np.eye(2), atol=.004, rtol=0):
        return False
    return all(np.allclose(chosen[name]['transform'], anchor, atol=.002, rtol=0)
               for name in ('SilverMBuilding_D_Des', 'SilverMBuilding_D_F01', UPPER, TOWER))


def matches(slug, parts):
    try:
        if slug != 'miramar' or Counter(p['name'] for p in parts) != NAMES:
            return False
        if len({p['key'] for p in parts}) != len(parts):
            return False
        return _same_frame({p['name']: p for p in parts})
    except (KeyError, TypeError, ValueError):
        return False


def _shape(part):
    return unary_union([Polygon(r).buffer(0) for r in part['outlines'] if len(r) >= 3])


def _validate_part(part, anchor, *, base):
    bounds, area, heights = SOURCE[part['name']]
    points = np.asarray([v for ring in part['outlines'] for v in ring], dtype=float)
    local = (points - anchor[4:]) @ np.linalg.inv(anchor[:4].reshape(2, 2))
    extent = np.r_[local.min(axis=0), local.max(axis=0)]
    if not np.allclose(extent, bounds, atol=.08, rtol=0):
        raise ValueError('unexpected local extent')
    if abs(_shape(part).area - area) > max(1.5, area * .01):
        raise ValueError('unexpected source area')
    if not np.allclose(np.asarray(part['vertical_bounds_m']) - base, heights, atol=.04, rtol=0):
        raise ValueError('unexpected source heights')


def _sources(parts):
    chosen = {p['name']: p for p in parts}
    body = chosen[BODY]
    anchor = np.asarray(body['transform'], dtype=float)
    base = float(body['origin_height_m'])
    if not np.isfinite(base):
        raise ValueError('invalid base height')
    for name in SOURCE:
        _validate_part(chosen[name], anchor, base=base)
    return chosen, base


def _at_height(faces, height):
    return unary_union([Polygon(face[:, (0, 2)]) for face in faces
                        if np.all(np.abs(face[:, 1] - height) < .015)])


def _roof_faces(old, *, high):
    names = [k for k in old if k.startswith('roof_')]
    if len(names) != 1:
        raise ValueError('ambiguous roof')
    key = names[0]
    faces = np.asarray(old[key])
    if faces.ndim != 3 or faces.shape[1:] != (3, 3) or not np.isfinite(faces).all():
        raise ValueError('invalid roof')
    if len({tuple(sorted(map(tuple, f))) for f in faces}) != len(faces):
        raise ValueError('duplicate roof faces')
    if not np.all(np.min(np.abs(faces[:, :, 1, None] - [high, high - THICKNESS]), axis=2) < .02):
        raise ValueError('unexpected roof heights')
    return key, faces


def _roof(old, chosen, *, base):
    high = base + 20.47
    key, faces = _roof_faces(old, high=high)
    plan = _at_height(faces, high)
    source = _shape(chosen[BODY]).union(_shape(chosen[TOWER]))
    if not 750 < plan.area < 850 or plan.difference(source).area > 70:
        raise ValueError('unexpected roof projection')
    if source.difference(plan.buffer(.02)).area > 1:
        raise ValueError('roof does not cover source')
    return key, plan, high


def _support(old, upper, *, base):
    height = base + 10.37
    slabs = [np.asarray(v) for k, v in old.items() if k.startswith('slab_')]
    plans = [_at_height(v, height) for v in slabs if len(v)]
    support = unary_union(plans)
    if support.intersection(upper).area < upper.area * .95:
        raise ValueError('insufficient floor support')
    return support


def _samples(region, field, *, low):
    values = []
    minx, minz, maxx, maxz = region.bounds
    for x in np.arange(np.floor(minx), maxx, 1.):
        for z in np.arange(np.floor(minz), maxz, 1.):
            if region.contains(Point(x, z)):
                values.append(field.sample(x, z, raw=True))
    values = np.asarray(values, dtype=float)
    if len(values) < 20 or not np.isfinite(values).all():
        raise ValueError('insufficient DSM samples')
    if np.mean(np.abs(values - low) < 1.) < .8:
        raise ValueError('DSM does not support a flat roof')


def _regions(chosen, old, field, *, plan, base):
    upper = _shape(chosen[UPPER])
    _support(old, upper, base=base)
    tower = plan.intersection(_shape(chosen[TOWER]))
    chimney = _shape(chosen[CHIMNEY])
    lower = plan.difference(tower).difference(chimney)
    support = unary_union([_shape(chosen[name]) for name in
                           (BODY, UPPER, 'SilverMBuilding_D_F01')])
    if lower.difference(support.buffer(.1)).area > 1:
        raise ValueError('roof extends beyond source buildings')
    if tower.is_empty or lower.is_empty:
        raise ValueError('missing roof region')
    _samples(lower, field, low=base + 12.73)
    return tower, lower, chimney


def _replacement(plan, tower, lower, *, low, high, chimney):
    higher = prism(tower, bottom=high - THICKNESS, top=high)
    lowered = prism(set_precision(lower, .005), bottom=low - THICKNESS, top=low)
    if not len(higher) or not len(lowered):
        raise ValueError('empty replacement')
    combined = _at_height(higher, high).union(_at_height(lowered, low)).union(chimney)
    if plan.difference(combined).area > .25:
        raise ValueError('replacement has gaps')
    return np.concatenate((higher, lowered))


def _clip_face(face, low):
    vertices = []
    for start, end in zip(face, np.roll(face, -1, axis=0)):
        inside, next_inside = start[1] <= low, end[1] <= low
        if inside:
            vertices.append(start)
        if inside != next_inside:
            factor = (low - start[1]) / (end[1] - start[1])
            vertices.append(start + factor * (end - start))
    triangles = [np.array([vertices[0], vertices[i], vertices[i + 1]])
                 for i in range(1, len(vertices) - 1)]
    return [f for f in triangles if np.linalg.norm(np.cross(f[1] - f[0], f[2] - f[0])) > 1e-7]


def _trim_layer(faces, region, *, low):
    faces = np.asarray(faces)
    if faces.ndim != 3 or faces.shape[1:] != (3, 3) or not np.isfinite(faces).all():
        raise ValueError('invalid walls')
    result = []
    for face in faces:
        projection = MultiPoint(face[:, (0, 2)]).convex_hull
        if face[:, 1].max() > low and region.covers(projection):
            result.extend(_clip_face(face, low))
        else:
            result.append(face)
    return np.asarray(result, dtype=faces.dtype).reshape(-1, 3, 3)


def _trim_walls(old, *, plan, tower, chimney, low):
    names = [key for key in old if key.startswith('wall_')]
    if not names:
        raise ValueError('missing walls')
    region = plan.buffer(.1).difference(tower.buffer(.08)).difference(chimney.buffer(.1))
    return {key: _trim_layer(old[key], region, low=low) for key in names}


def build(parts, old, field):
    if not matches('miramar', parts):
        return None
    try:
        chosen, base = _sources(parts)
        key, plan, high = _roof(old, chosen, base=base)
        tower, lower, chimney = _regions(chosen, old, field, plan=plan, base=base)
        low = base + 12.73
        roof = _replacement(plan, tower, lower, low=low, high=high, chimney=chimney)
        walls = _trim_walls(old, plan=plan, tower=tower, chimney=chimney, low=low)
        return {**old, **walls, key: roof}
    except (KeyError, TypeError, ValueError, AttributeError, np.linalg.LinAlgError):
        return None

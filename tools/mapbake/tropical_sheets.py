"""Restore surveyed warehouse roof patches without replacing existing geometry."""
from collections import Counter

import numpy as np
from engine.normalize import instance_record
from shapely import constrained_delaunay_triangles, get_parts, union_all
from shapely.geometry import LineString, Polygon
from shapely.ops import split
from forms import Mesh
from survey import EMPTY, heights
from warehouse_pads import FLOOR

DOCK = 'BM_DES_Dock_Roof'
PREFIX = 'SM_DES_Bootcamp_Warehouse_Roof_Modul_'
RAIL = PREFIX + '04'
POST = 'SM_DES_FloorMetalBeam_400_01'
FRAME = Counter({POST: 14, FLOOR: 1, PREFIX+'01': 4, PREFIX+'02': 8,
                 PREFIX+'03': 4, RAIL: 5, PREFIX+'05': 6})
LAYOUTS = [FRAME + Counter({DOCK: n}) for n in (8, 12)]
# The centre purlin identifies each surveyed roof, including the shared
# 7_6 / 7_7 placement. A nearby already reconstructed roof is excluded.
ANCHORS = {
    '4_12/b/66': (1154.75, 3293.23), '7_6/b/38': (1963.91, 1759.47),
    '7_7/b/295': (1898.26, 1800.72), '7_7/b/361': (2012.41, 1800.72),
    '7_7/b/212': (2005.64, 1890.44), '7_7/b/608': (2006.15, 1967.33),
    '12_13/b/129': (3273.69, 3544.52), '12_13/b/38': (3261.22, 3403.06),
}
RAIL_BOUNDS = [-.15, 0, -.11, .15, 48.12, .11]
SHEET_BOUNDS = [-.01, -.02, -.1, 3.08, 2.25, 0]
BAND = .3


def matches(slug, parts):
    if slug != 'sanhok' or Counter(p.get('name') for p in parts) not in LAYOUTS:
        return False
    return any(p.get('key') in ANCHORS for p in parts)


def collect(snapshot):
    if snapshot.slug != 'sanhok':
        return
    for uid in sorted(ANCHORS):
        owner = uid.split('/')[0]
        job = snapshot.jobs.get(owner)
        if not job:
            continue
        family = next((f for f in job.get('families', ()) if uid in f), ())
        if not family:
            continue
        rows = dict(job['instances'])
        if owner == '7_7' and '7_6' in snapshot.jobs:
            rows.update(snapshot.jobs['7_6']['instances'])
        parts = _assembly(rows, snapshot.models, family)
        if matches(snapshot.slug, parts):
            yield owner, parts


def _registration(rails, values):
    if values.shape != (5, 6) or not np.isfinite(values).all():
        return None
    basis = values[0, :4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.005):
        return None
    if not np.allclose(values[:, :4], values[0, :4], atol=.005):
        return None
    if any(not np.allclose(p['local_bounds_m'], RAIL_BOUNDS, atol=.02) for p in rails):
        return None
    return basis


def _ridge(rails, values, basis):
    local = (values[:, 4:] - values[0, 4:]) @ np.linalg.inv(basis)
    order = np.argsort(local[:, 0])
    widths = np.diff(local[order, 0])
    if np.ptp(local[:, 1]) > .15 or not np.allclose(widths, [2.94, 5.84, 5.84, 2.94], atol=.15):
        return None
    ridge = order[2]
    anchor = ANCHORS.get(rails[ridge].get('key'))
    if anchor is None or np.linalg.norm(values[ridge, 4:] - anchor) > .1:
        return None
    return ridge, abs(local[:, 0] - local[ridge, 0])


def _rail_footprint(part):
    ends = Mesh(part).world([(0, 0, 0), (0, 0, RAIL_BOUNDS[4])])
    return LineString(ends[:, ::2]).buffer(.15, cap_style='flat')


def _frame(parts):
    rails = [p for p in parts if p['name'] == RAIL]
    t = np.asarray([p['transform'] for p in rails], dtype=float)
    h = np.asarray([p['origin_height_m'] for p in rails], dtype=float)
    basis = _registration(rails, t)
    if basis is None or not np.isfinite(h).all():
        return None
    fit = _ridge(rails, t, basis)
    if fit is None:
        return None
    ridge, distance = fit
    slope, intercept = np.polyfit(distance, h, 1)
    if not -.12 < slope < -.07 or np.max(abs(h - (slope*distance + intercept))) > .10:
        return None
    return t[ridge, 4:], basis[0], slope, intercept + .05, union_all(list(map(_rail_footprint, rails)))


def _height(xy, frame):
    origin, axis, slope, ridge, _ = frame
    return ridge + slope * abs((xy-origin) @ axis)


def _fragments(part, frame):
    pivot = np.asarray(part['transform'][4:], dtype=float)
    if (pivot.shape != (2,) or not np.isfinite(pivot).all()
            or abs(part['origin_height_m'] - _height(pivot, frame)) > .5
            or not np.allclose(part['local_bounds_m'], SHEET_BOUNDS, atol=.02)):
        raise ValueError('roof placement differs from surveyed frame')
    outline = union_all([Polygon(r) for r in part['outlines']])
    if not outline.is_valid or not 20 < outline.area < 35:
        raise ValueError('invalid roof outline')
    return outline.buffer(.08), part['roof_facets']


def _pieces(outline, facets):
    if sum(len(f['outlines']) for f in facets) != 5:
        raise ValueError('unexpected roof fragments')
    for facet in facets:
        for ring in facet['outlines']:
            shape = Polygon(ring)
            if not shape.is_valid or not .01 < shape.area < 25 or shape.difference(outline).area > .02:
                raise ValueError('invalid roof projection')
            yield shape


def _patches(parts, frame, supports=None):
    bearing = frame[4] if supports is None else union_all([frame[4], supports])
    return [shape for p in parts if p['name'] == DOCK
            for shape in _pieces(*_fragments(p, frame)) if shape.intersection(bearing).area > .02]


def _covered(shape, layers, frame):
    low, high = np.asarray(shape.bounds).reshape(2, 2)
    covered = []
    for name, faces in layers.items():
        if not name.startswith(('roof_', 'slab_', 'deck_')) or not len(faces):
            continue
        lo, hi = faces.min(axis=1), faces.max(axis=1)
        mask = np.all((hi[:, (0, 2)] >= low) & (lo[:, (0, 2)] <= high), axis=1)
        for face in faces[mask]:
            xy = face[:, (0, 2)]
            if np.max(abs(face[:, 1] - _height(xy, frame))) > BAND:
                continue
            poly = Polygon(xy)
            if poly.is_valid and poly.area > .0001:
                covered.append(poly)
    return union_all(covered)


def _faces(shape, frame):
    result = []
    origin, axis = frame[:2]
    along = np.array([-axis[1], axis[0]])
    ridge = LineString([origin - along*100, origin + along*100])
    for polygon in get_parts(shape):
        if polygon.geom_type != 'Polygon' or polygon.area < .01:
            continue
        for side in get_parts(split(polygon, ridge)):
            for tri in get_parts(constrained_delaunay_triangles(side)):
                xy = np.asarray(tri.exterior.coords)[:3]
                points = np.column_stack((xy[:, 0], _height(xy, frame), xy[:, 1]))
                result.extend((points, points[::-1]))
    triangles = np.asarray(result, dtype='<f4').reshape(-1, 3, 3)
    a, b, c = triangles.transpose(1, 0, 2)
    return triangles[np.any(np.cross(b-a, c-a) != 0, axis=1)]


def _assembly(rows, models, family):
    def part(k):
        row = rows[k]
        return instance_record(row, models[row[0]], key=k)

    parts = [part(k) for k in family]
    frame = _frame(parts)
    if frame is None:
        return []
    center, axis = frame[:2]
    along = np.array([-axis[1], axis[0]])
    for uid, row in rows.items():
        if uid in family or models[row[0]]['name'] not in {POST, FLOOR, DOCK}:
            continue
        offset = row[5:7] - center
        if abs(offset @ axis) <= 13.5 and -2. <= offset @ along <= 50.:
            parts.append(part(uid))
    return parts


def _feet(parts, layers, frame):
    posts = [p for p in parts if p['name'] == POST]
    feet = np.array([Mesh(p).world([.15, 0, .15])[::2] for p in posts])
    floor = next(p for p in parts if p['name'] == FLOOR)
    base = floor['vertical_bounds_m'][1]
    # The original export labelled the floor as a roof. A rebuilt tile
    # presents the same triangles in its ground-floor slab batch.
    cap = np.maximum(heights(layers.get('slab_0', EMPTY), feet),
                     heights(layers.get('roof_0', EMPTY), feet))
    if not np.allclose(cap, base, atol=.05, rtol=0):
        return None
    if not np.allclose([p['origin_height_m'] for p in posts], base-.55, atol=.07):
        return None
    return (feet, base) if _post_grid(feet, frame) else None


def _post_grid(feet, frame):
    origin, axis = frame[:2]
    local = (feet-origin) @ np.array([axis, [-axis[1], axis[0]]]).T
    if not np.allclose(abs(local[:, 0]), 11.8, atol=.2):
        return None
    rows = [feet[local[:, 0] < 0], feet[local[:, 0] > 0]]
    stations = [0., 8.2, 16.1, 24.2, 32.4, 40.3, 48.1]
    for row in rows:
        offsets = (row-origin) @ np.array([-axis[1], axis[0]])
        if len(row) != 7 or not np.allclose(np.sort(offsets), stations, atol=.28):
            return None
    return True


def _confirmed(error):
    # The surface grid resolves the ridge better than the damaged eaves.
    return error.min() >= -1.1 and error.max() <= .75 and np.median(abs(error)) < .45


def _ribs(parts, field, frame):
    trusses = [p for p in parts if p['name'] in (PREFIX+'01', PREFIX+'02')]
    pivots = np.array([p['transform'][4:] for p in trusses])
    peak = np.array([field.sample(x, z, raw=True) for x, z in pivots])
    if not _confirmed(peak - frame[3]):
        return None
    if not np.allclose([p['vertical_bounds_m'][1] for p in trusses], frame[3], atol=.12):
        return None
    if not np.allclose((pivots-frame[0]) @ frame[1], 0., atol=.1):
        return None
    return pivots


def _skeleton(parts, frame, support):
    (feet, base), pivots = support
    mesh = Mesh(dict(transform=(1, 0, 0, 1, 0, 0), origin_height_m=0))

    def high(xz, drop):
        return (xz[0], _height(xz, frame) - drop, xz[1])

    # Extend the placed short posts to the measured rib height. The projected
    # sheet fragments are attached to the five continuous purlins.
    along = np.array([-frame[1][1], frame[1][0]])
    for xz in feet:
        offsets = (pivots-xz) @ along
        gap = offsets[np.argmin(abs(offsets))]
        if abs(gap) > .32:
            return None
        mesh.beam((xz[0], base-.05, xz[1]), high(xz, .13), .32)
        if abs(gap) > .08:
            seat = np.sign(gap) * along * .10
            mesh.beam(high(xz-seat, .18), high(xz + gap*along, .18), .23, role='roof')
    for apex in pivots:
        for side in (-1, 1):
            edge = apex + side * 12.05 * frame[1]
            mesh.beam(high(edge, .18), high(apex, .18), .22, role='roof')
    for p in parts:
        if p['name'] == RAIL:
            a, b = Mesh(p).world([(0, 0, 0), (0, 0, 48.12)])[:, ::2]
            mesh.beam(high(a, .09), high(b, .09), .21, role='roof')
    return mesh


def restore(parts, layers, field):
    if not matches('sanhok', parts) or field is None:
        return None
    try:
        frame = _frame(parts)
        if frame is None:
            return None
        feet = _feet(parts, layers, frame)
        ribs = _ribs(parts, field, frame)
        if feet is None or ribs is None:
            return None
        mesh = _skeleton(parts, frame, (feet, ribs))
        if mesh is None:
            return None
        supports = _covered(frame[4].buffer(5), {'roof_0': mesh.faces('roof_0')}, frame)
        shape = union_all(_patches(parts, frame, supports))
        if shape.is_empty or not _covered(shape, layers, frame).is_empty:
            return None
        faces = _faces(shape, frame)
        return {'roof_0': np.concatenate((mesh.faces('roof_0'), faces)),
                'wall_0': mesh.faces('wall_0')}
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

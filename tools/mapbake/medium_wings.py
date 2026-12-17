"""Restore isolated Sanhok medium-house sheets on surveyed roof planes."""
from collections import defaultdict
from math import floor

import numpy as np
from engine.normalize import instance_record
from shapely import constrained_delaunay_triangles, get_parts, union_all
from shapely.geometry import MultiPoint, Polygon
from shapely.ops import nearest_points

from forms import Mesh

PREFIX = 'SM_DES_HS_Rural_Medium_01_Roof_Sheet_'
BOUNDS = {'01': (-1.12, -.94, -.07, 1.11, .94, .11),
          '02': (-1.27, -.91, -.03, 1.30, .91, .01),
          '03': (-1.32, -.81, -.07, 1.33, .81, .05)}
NAMES = {PREFIX + suffix for suffix in BOUNDS}
RADIUS = 12.
COUNT = 13
MAX_ERROR = .08
MIN_AREA = .1
MAX_SPACING = 3.
MIN_SPACING = .3
SUPPORT_DISTANCE = .02
SUPPORT_SPAN = 4.
CONTACT_HEIGHT = .20
TERRAIN_MIN = 2.
TERRAIN_MAX = 8.5
SURFACE_ERROR = 4.

def _cell(point):
    return tuple(floor(v / RADIUS) for v in point)

def _near(grid, point):
    x, z = _cell(point)
    for i in range(x-1, x+2):
        for j in range(z-1, z+2):
            yield from grid.get((i, j), ())

def _valid_transform(part):
    t = np.asarray(part['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return False
    a, b = t[:2], t[2:4]
    lengths = np.linalg.norm(a), np.linalg.norm(b)
    return (.50 < lengths[0] < .85 and .65 < lengths[1] < .85
            and abs(a @ b) < .03 * lengths[0] * lengths[1]
            and np.linalg.det(t[:4].reshape(2, 2)) > .25)

def _peers(target, nearby):
    t = np.asarray(target['transform'], dtype=float)
    axis = t[:2] / np.linalg.norm(t[:2])
    found = []
    for part in nearby:
        if not _valid_transform(part):
            continue
        other = np.asarray(part['transform'], dtype=float)
        direction = other[:2] / np.linalg.norm(other[:2])
        if np.linalg.norm(other[4:] - t[4:]) <= RADIUS and direction @ axis > .998:
            found.append(part)
    return found

def _spacing(delta, across):
    gaps = np.diff(np.sort(delta @ across))
    distances = np.linalg.norm(delta[:, None, :] - delta[None, :, :], axis=2)
    distances += np.eye(len(delta)) * RADIUS
    return bool(np.max(gaps) < MAX_SPACING and np.min(distances) > MIN_SPACING)

def _geometry_valid(coordinates, directions, heights, *, axes):
    delta, x, z = coordinates
    axis, across = axes
    return (np.min(directions @ axis) >= .998 and np.isfinite(heights).all()
            and 1.9 < np.ptp(x) < 2.4 and 9 < np.ptp(z) < 11.5
            and np.all(np.linalg.norm(delta, axis=1) <= RADIUS)
            and _spacing(delta, across))

def _slope(x, height):
    slope, intercept = np.polyfit(x, height, 1)
    if not -.90 < slope < -.77 or np.max(abs(height - (slope*x + intercept))) > MAX_ERROR:
        return None
    return slope, intercept

def _plane(target, parts):
    if len(parts) != COUNT or any(p.get('name') not in NAMES for p in parts):
        return None
    if not all(_valid_transform(p) for p in parts):
        return None
    t = np.asarray(target['transform'], dtype=float)
    axis = t[:2] / np.linalg.norm(t[:2])
    across = np.array([-axis[1], axis[0]])
    transforms = np.asarray([p['transform'] for p in parts], dtype=float)
    directions = transforms[:, :2] / np.linalg.norm(transforms[:, :2], axis=1)[:, None]
    delta = transforms[:, 4:] - t[4:]
    x, z = delta @ axis, delta @ across
    height = np.asarray([p['origin_height_m'] for p in parts], dtype=float)
    if not _geometry_valid((delta, x, z), directions, height, axes=(axis, across)):
        return None
    fit = _slope(x, height)
    return (axis, *fit) if fit is not None else None

def _pure_families(job, models):
    rows = dict(job.get('instances', ()))
    allowed = set()
    for family in job.get('families', ()):
        if all(models[rows[uid][0]]['name'] in NAMES for uid in family):
            allowed.update(family)
    return allowed

def _index(snapshot):
    grid, targets = defaultdict(list), []
    for owner, job in snapshot.jobs.items():
        allowed = _pure_families(job, snapshot.models)
        for uid, row in job.get('instances', ()):
            model = snapshot.models[row[0]]
            if model['name'] not in NAMES:
                continue
            part = instance_record(row, model, key=uid)
            if not _valid_transform(part):
                continue
            grid[_cell(part['transform'][4:])].append(part)
            if uid in allowed:
                targets.append((owner, part))
    return grid, targets

def _groups(grid, targets):
    groups = {}
    for owner, target in targets:
        peers = _peers(target, _near(grid, target['transform'][4:]))
        if _plane(target, peers) is None:
            continue
        identity = tuple(sorted(p['key'] for p in peers))
        entry = groups.setdefault((owner, identity), (peers, set()))
        entry[1].add(target['key'])
    return groups

def _unambiguous(groups):
    memberships = defaultdict(set)
    for _, identity in groups:
        for key in identity:
            memberships[key].add(identity)
    return {key for key, identities in memberships.items() if len(identities) == 1}

def collect(snapshot):
    if snapshot.slug != 'sanhok':
        return
    groups = _groups(*_index(snapshot))
    unambiguous = _unambiguous(groups)
    for (owner, identity), (parts, eligible) in groups.items():
        if not set(identity) <= unambiguous:
            continue
        first = min(eligible)
        ordered = sorted(parts, key=lambda part: part['key'])
        head = next(p for p in ordered if p['key'] == first).copy()
        head['eligible_sheet_ids'] = sorted(eligible)
        yield owner, [head] + [p for p in ordered if p['key'] != first]

def _shape(part):
    bounds = BOUNDS[part['name'][-2:]]
    if not np.allclose(part['local_bounds_m'], bounds, atol=.02, rtol=0):
        return None
    if len(part['outlines']) != 1:
        return None
    ring = np.asarray(part['outlines'][0], dtype=float)
    t = np.asarray(part['transform'], dtype=float)
    local = (ring - t[4:]) @ np.linalg.inv(t[:4].reshape(2, 2))
    if (not np.isfinite(local).all() or np.any(local < np.array(bounds[:2]) - .04)
            or np.any(local > np.array(bounds[3:5]) + .04)):
        return None
    shape = Polygon(ring)
    return shape if shape.is_valid and MIN_AREA < shape.area < 5 else None

def _faces(part, shape, fit):
    axis, slope, height = fit
    origin = np.asarray(part['transform'][4:], dtype=float)
    mesh = Mesh({'transform': [1, 0, 0, 1, 0, 0], 'origin_height_m': 0})
    for triangle in get_parts(constrained_delaunay_triangles(shape)):
        xy = np.asarray(triangle.exterior.coords)[:3]
        y = height + (xy - origin) @ axis * slope
        points = np.column_stack((xy[:, 0], y, xy[:, 1]))
        mesh.triangle(points, role='roof')
        mesh.triangle(points[::-1], role='roof')
    faces = mesh.faces('roof_0')
    area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
    return faces[area > 1e-7]

def _collision(shape, faces, layers):
    low, high = faces.min(axis=(0, 1)), faces.max(axis=(0, 1))
    for name, existing in layers.items():
        if name.lower() == 'ground' or not len(existing):
            continue
        lo, hi = existing.min(axis=1), existing.max(axis=1)
        mask = np.all((hi >= low) & (lo <= high), axis=1)
        for face in existing[mask]:
            if shape.intersects(MultiPoint(face[:, (0, 2)]).convex_hull):
                return True
    return False

def _terrain(parts, field):
    if field is None:
        return False
    positions = np.asarray([p['transform'][4:] for p in parts])
    heights = np.asarray([p['origin_height_m'] for p in parts])
    ground = np.asarray(field.sample(positions[:, 0], positions[:, 1], raw=False))
    surface = np.asarray(field.sample(positions[:, 0], positions[:, 1], raw=True))
    if ground.shape != heights.shape or surface.shape != heights.shape:
        return False
    rise = heights - ground
    return (np.isfinite([ground, surface]).all() and np.all(rise >= TERRAIN_MIN)
            and np.all(rise <= TERRAIN_MAX) and np.all(abs(heights-surface) <= SURFACE_ERROR))

def _wall_points(shape, layers):
    low = np.array(shape.bounds[:2]) - SUPPORT_DISTANCE
    high = np.array(shape.bounds[2:]) + SUPPORT_DISTANCE
    for name, faces in layers.items():
        if not name.startswith('wall_') or not len(faces):
            continue
        lo, hi = faces.min(axis=1), faces.max(axis=1)
        inside = np.all((hi[:, (0, 2)] >= low) & (lo[:, (0, 2)] <= high), axis=1)
        for face in faces[inside & (hi[:, 1] - lo[:, 1] >= 1.)]:
            footprint = MultiPoint(face[:, (0, 2)]).convex_hull
            if shape.distance(footprint) <= SUPPORT_DISTANCE:
                point = nearest_points(shape, footprint)[0]
                yield np.asarray(point.coords[0]), face

def _support(shape, parts, layers, *, field, fit):
    axis, slope, height = fit
    origin = np.asarray(parts['transform'][4:])
    cross = np.array([-axis[1], axis[0]])
    positions = []
    for point, face in _wall_points(shape, layers):
        ground = float(field.sample(*point, raw=False))
        bottom, top = face[:, 1].min(), face[:, 1].max()
        roof = height + (point-origin) @ axis * slope
        if np.isfinite(ground) and abs(bottom-ground) <= .5 and abs(roof-top) <= CONTACT_HEIGHT:
            positions.append((point-origin) @ cross)
    return len(positions) >= 2 and np.ptp(positions) >= SUPPORT_SPAN

def _clear_shapes(parts, layers, *, reference, fit):
    eligible = set(parts[0]['eligible_sheet_ids'])
    if not eligible or parts[0]['key'] not in eligible:
        return []
    if not eligible <= {p['key'] for p in parts}:
        return []
    shapes = []
    for part in parts:
        if part['key'] not in eligible:
            continue
        shape = _shape(part)
        if shape is None:
            return []
        faces = _faces(reference, shape, fit)
        if len(faces) and not _collision(shape, faces, layers):
            shapes.append(shape)
    return shapes

def _prepare(parts, field):
    if len(parts) != COUNT or not _terrain(parts, field):
        return None
    reference = min(parts, key=lambda part: part['key'])
    fit = _plane(reference, parts)
    shapes = [_shape(part) for part in parts]
    if fit is None or any(shape is None for shape in shapes):
        return None
    return reference, fit, shapes

def restore(parts, layers, field):
    try:
        data = _prepare(parts, field)
        if data is None:
            return None
        reference, fit, shapes = data
        if not _support(union_all(shapes), reference, layers, field=field, fit=fit):
            return None
        clear = _clear_shapes(parts, layers, reference=reference, fit=fit)
        if not clear:
            return None
        faces = _faces(reference, union_all(clear), fit)
        return {'roof_0': faces} if len(faces) and np.isfinite(faces).all() else None
    except (KeyError, TypeError, ValueError, IndexError, np.linalg.LinAlgError):
        return None

def review_skip(owner, parts, layers, *, field):
    try:
        data = _prepare(parts, field)
        if data is None:
            reason = 'Roof plane or terrain could not be verified.'
        else:
            reference, fit, shapes = data
            if not _support(union_all(shapes), reference, layers, field=field, fit=fit):
                reason = 'Roof sheets lack verified ground-to-roof support.'
            elif not _clear_shapes(parts, layers, reference=reference, fit=fit):
                reason = 'Roof projections collide with existing geometry.'
            else:
                return None
        x, z = parts[0]['transform'][4:]
        return dict(tile=owner, uid=parts[0]['key'], status='review', kind='roof support',
                    x=round(x, 1), z=round(z, 1), model=parts[0]['name'],
                    reason=reason)
    except (KeyError, TypeError, ValueError, IndexError, np.linalg.LinAlgError):
        return None

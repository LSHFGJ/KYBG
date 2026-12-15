"""Restore surveyed eight-post asbestos sheds without filling missing sheets."""
from collections import Counter, defaultdict
from math import floor
import numpy as np
from engine.normalize import instance_record
from shapely import constrained_delaunay_triangles
from shapely.geometry import Polygon

from forms import Mesh

ROOF = 'SM_Baltic_HS_Asbestos_Roof_'
BEAM = 'SM_Baltic_HS_Sheed_Beam_'
RIDGE = ROOF + '07'
SHEETS = {ROOF + '05', ROOF + '06'}
POSTS = {BEAM + '07', BEAM + '09'}
NAMES = SHEETS | POSTS | {RIDGE}
CELL = 16.
PITCH_MIN, PITCH_MAX = .45, .90
THICKNESS = .08
BOUNDS = {
    RIDGE: (0, -.24, -.08, 4.85, .24, .09),
    ROOF+'05': (-.38, -.58, -.02, .38, .58, .03),
    ROOF+'06': (-.37, -.51, -.03, .37, .51, .02),
    BEAM+'07': (-.09, -1.41, -.06, .09, 1.41, .06),
    BEAM+'09': (-.11, -1.16, -.09, .11, 1.16, .09),
}

def _cell(part):
    x, z = part['transform'][4:]
    return floor(x / CELL), floor(z / CELL)

def _nearby(part, grid):
    x, z = _cell(part)
    return [p for i in range(x-1, x+2) for j in range(z-1, z+2)
            for p in grid.get((i, j), ())]

def _frame(ridge):
    t = np.asarray(ridge['transform'], float)
    axis = t[:2]
    length = np.linalg.norm(axis)
    if not .87 < length < 1.05 or not .95 < np.linalg.norm(t[2:4]) < 1.05:
        raise ValueError('unexpected ridge scale')
    axis /= length
    return t[4:], axis, np.array([-axis[1], axis[0]])

def _coordinates(frame, part):
    origin, axis, side = frame
    delta = np.asarray(part['transform'][4:]) - origin
    return np.array([delta @ axis, delta @ side])

def _post(part, ridge):
    t = np.asarray(part['transform'], float)
    return (part['name'] in POSTS and 1.16 < np.linalg.norm(t[:2]) < 1.31
            and np.linalg.norm(t[2:4]) < .06
            and 3.15 < ridge['origin_height_m'] - part['origin_height_m'] < 3.55)

def _ridge_pair(ridge, candidates):
    frame = _frame(ridge)
    matches = []
    for p in candidates:
        if p is ridge or p['name'] != RIDGE:
            continue
        x, z = _coordinates(frame, p)
        try:
            _, axis, _ = _frame(p)
        except ValueError:
            continue
        if (3.8 < x < 4.2 and abs(z) < .12 and frame[1] @ axis > .995
                and abs(p['origin_height_m'] - ridge['origin_height_m']) < .06):
            matches.append(p)
    return matches[0] if len(matches) == 1 else None

def _post_layout(ridge, candidates):
    frame = _frame(ridge)
    rows = [[], []]
    for p in candidates:
        if not _post(p, ridge):
            continue
        x, z = _coordinates(frame, p)
        if -.3 < x < 8.6 and 1.85 < abs(z) < 2.25:
            rows[int(z > 0)].append((x, p))
    return _check_rows(rows)

def _check_rows(rows):
    if sorted(map(len, rows)) != [3, 5]:
        return None
    rows = [sorted(row, key=lambda item: item[0]) for row in rows]
    short, long = sorted(rows, key=len)
    if not (7.7 < short[-1][0] - short[0][0] < 8.5):
        return None
    if not _paired(short, long):
        return None
    if Counter(p['name'] for row in rows for _, p in row) != Counter({BEAM+'07': 5, BEAM+'09': 3}):
        return None
    return [[p for _, p in row] for row in rows]

def _paired(short, long):
    aligned = all(min(abs(x-y) for y, _ in long) <= .2 for x, _ in short)
    gaps = np.diff([x for x, _ in long])
    return aligned and np.allclose(gaps, [1.02, 1.78, 1.53, 3.74], atol=.12, rtol=0)

def _sheet_candidate(ridge, frame, part):
    if part['name'] not in SHEETS:
        return False
    x, z = _coordinates(frame, part)
    if not (-.15 < x < 8.65 and .45 < abs(z) < 1.95):
        return False
    pitch = (ridge['origin_height_m'] - part['origin_height_m']) / abs(z)
    return PITCH_MIN < pitch < PITCH_MAX

def _sheets(ridge, candidates):
    frame = _frame(ridge)
    found = [p for p in candidates if _sheet_candidate(ridge, frame, p)]
    sides = [np.sign(_coordinates(frame, p)[1]) for p in found]
    if len(found) < 4 or set(sides) != {-1., 1.}:
        return None
    return found if {p['name'] for p in found} == SHEETS else None

def _assemble(ridge, candidates):
    other = _ridge_pair(ridge, candidates)
    posts = _post_layout(ridge, candidates)
    sheets = _sheets(ridge, candidates)
    if other is None or posts is None or sheets is None:
        return None
    return [ridge, other, *posts[0], *posts[1], *sheets]

def _mixed(job, models):
    rows = dict(job.get('instances', []))
    mixed = set()
    for family in job.get('families', []):
        names = {models[rows[uid][0]]['name'] for uid in family}
        if not all(name in NAMES or name in {ROOF+'02', ROOF+'03', ROOF+'04'}
                   for name in names):
            mixed.update(family)
    return mixed

def _blocked(ridge, candidates):
    frame = _frame(ridge)
    return any(p.get('mixed', False) and -.4 < _coordinates(frame, p)[0] < 8.9
               and abs(_coordinates(frame, p)[1]) < 2.4
               and abs(p['origin_height_m']-ridge['origin_height_m']) < 4
               for p in candidates)

def _index(snapshot):
    grid, ridges = defaultdict(list), []
    for owner, job in snapshot.jobs.items():
        mixed = _mixed(job, snapshot.models)
        for uid, row in job.get('instances', []):
            model = snapshot.models[row[0]]
            if model['name'] not in NAMES:
                continue
            part = instance_record(row, model, key=uid)
            part['mixed'] = uid in mixed
            grid[_cell(part)].append(part)
            if part['name'] == RIDGE and not part['mixed']:
                ridges.append((owner, part))
    return grid, ridges

def _group(owner, ridge, grid):
    try:
        nearby = _nearby(ridge, grid)
        if _blocked(ridge, nearby):
            return None
        parts = _assemble(ridge, nearby)
        if parts and all(p['key'].split('/')[0] == owner for p in parts):
            return owner, parts
    except (ValueError, TypeError):
        return None
    return None

def collect(snapshot):
    if snapshot.slug != 'deston':
        return
    grid, ridges = _index(snapshot)
    groups = []
    for owner, ridge in ridges:
        group = _group(owner, ridge, grid)
        if group:
            groups.append(group)
    counts = Counter(p['key'] for _, parts in groups for p in parts)
    yield from ((owner, parts) for owner, parts in groups
                if all(counts[p['key']] == 1 for p in parts))

def _clear(ridge, layers):
    origin, axis, side = _frame(ridge)
    top = ridge['origin_height_m']
    for name, faces in layers.items():
        if name.lower() == 'ground' or not len(faces):
            continue
        points = np.asarray(faces, float)
        delta = points[:, :, ::2] - origin
        x, z = delta @ axis, delta @ side
        hit = ((x.max(1) >= -.3) & (x.min(1) <= 8.8) &
               (z.max(1) >= -2.3) & (z.min(1) <= 2.3) &
               (points[:, :, 1].max(1) > top-5) &
               (points[:, :, 1].min(1) < top+.2))
        if hit.any():
            return False
    return True

def _ground(posts, ridge, field):
    values = []
    for p in posts:
        x, z = p['transform'][4:]
        y = float(field.sample(x, z, raw=False))
        if not np.isfinite(y) or not 3.6 < ridge['origin_height_m']-y < 5.2:
            return None
        values.append(y)
    return values if np.ptp(values) < .65 else None

def _surface_ok(ridge, sheets, field):
    for p in sheets:
        x, z = p['transform'][4:]
        raw = float(field.sample(x, z, raw=True))
        if not np.isfinite(raw) or not -.35 <= raw-p['origin_height_m'] <= 1.2:
            return False
    return True

def _sheet(mesh, ridge, part):
    origin, axis, side = _frame(ridge)
    shape = Polygon(part['outlines'][0])
    if not shape.is_valid or not .1 < shape.area < 2:
        raise ValueError('invalid sheet outline')
    pitch = ((ridge['origin_height_m']-part['origin_height_m']) /
             abs(_coordinates((origin, axis, side), part)[1]))
    inv = np.linalg.inv(np.asarray(ridge['transform'][:4]).reshape(2, 2))
    for triangle in constrained_delaunay_triangles(shape).geoms:
        world = np.asarray(triangle.exterior.coords)[:3]
        local = (world-origin) @ inv
        offset = (world-origin) @ side
        height = -pitch * np.abs(offset)
        mesh.triangle([(x, y, z) for (x, z), y in zip(local, height)], role='roof')
        mesh.triangle([(x, y-THICKNESS, z) for (x, z), y in zip(local[::-1], height[::-1])], role='roof')

def _supports(mesh, ridge, rows, *, ground):
    matrix = np.asarray(ridge['transform'][:4]).reshape(2, 2)
    inverse = np.linalg.inv(matrix)
    origin = np.asarray(ridge['transform'][4:])
    top = ridge['origin_height_m']
    ends = []
    for p, y in zip([p for row in rows for p in row], ground):
        x, z = (np.asarray(p['transform'][4:])-origin) @ inverse
        h = -1.4
        mesh.box((x-.06, y-top, z-.06), (x+.06, h, z+.06))
    for row in rows:
        points = [(np.asarray(p['transform'][4:])-origin) @ inverse for p in row]
        left, right = min(points, key=lambda v: v[0]), max(points, key=lambda v: v[0])
        mesh.beam((left[0], -1.4, left[1]), (right[0], -1.4, right[1]), .12)
        ends.append((left, right))
    for a, b in zip(ends[0], ends[1]):
        x = (a[0]+b[0])/2
        mesh.beam((a[0], -1.4, a[1]), (x, 0, 0), .12)
        mesh.beam((b[0], -1.4, b[1]), (x, 0, 0), .12)

def _valid_parts(parts):
    ridge = parts[0]
    if any(not np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.02, rtol=0)
           for p in parts):
        return False
    matched = _assemble(ridge, parts)
    return bool(matched) and {p['key'] for p in matched} == {p['key'] for p in parts}

def _ready(parts, layers, field):
    if not _valid_parts(parts):
        return None
    ridge = parts[0]
    rows = _post_layout(ridge, parts)
    posts = [p for row in rows for p in row]
    sheets = [p for p in parts if p['name'] in SHEETS]
    ground = _ground(posts, ridge, field)
    if ground is None or not _clear(ridge, layers) or not _surface_ok(ridge, sheets, field):
        return None
    return rows, sheets, ground

def _result(mesh):
    result = {}
    for name in ('roof_0', 'wall_0'):
        faces = mesh.faces(name)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        result[name] = faces[area > 0]
    return result if all(len(faces) for faces in result.values()) else None

def restore(parts, layers, field):
    try:
        ready = _ready(parts, layers, field)
        if ready is None:
            return None
        ridge = parts[0]
        rows, sheets, ground = ready
        mesh = Mesh(ridge)
        _supports(mesh, ridge, rows, ground=ground)
        for part in sheets:
            _sheet(mesh, ridge, part)
        for part in parts[:2]:
            cap = Mesh(part)
            cap.footprint(part, THICKNESS, top=part['local_bounds_m'][5], role='roof')
            mesh.layers['roof_0'].append(cap.faces('roof_0'))
        return _result(mesh)
    except (IndexError, KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

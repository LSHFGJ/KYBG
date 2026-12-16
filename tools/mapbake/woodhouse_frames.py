"""Conservative support reconstruction from Woodhouse beam placements."""
import numpy as np
from shapely.geometry import LineString, MultiPoint, Polygon

from forms import Mesh

BEAM = 'SM_Baltic_HS_Sheed_Beam_09'
BEAM_BOUNDS = [-.11, -1.16, -.09, .11, 1.16, .09]
WIDTH = .2


def _local_layers(layers, mesh):
    corners = mesh.world([(x, 0, z) for x in (-3.2, 2.1) for z in (-4.2, 4.2)])
    low, high = corners[:, (0, 2)].min(axis=0), corners[:, (0, 2)].max(axis=0)
    result = {}
    for name, faces in layers.items():
        if not name.startswith(('wall_', 'roof_', 'deck_', 'slab_', 'stair_')):
            continue
        xy = faces[:, :, (0, 2)]
        mask = np.all((xy.max(axis=1) >= low) & (xy.min(axis=1) <= high), axis=1)
        result[name] = faces[mask]
    return result


def _frame_clear(mesh, layers):
    corners = mesh.world([(x, 0, z) for x, z in
                          [(-2.95, -3.94), (1.79, -3.94), (1.79, 3.93), (-2.95, 3.93)]])
    footprint = Polygon(corners[:, (0, 2)])
    for name, faces in layers.items():
        if not name.startswith(('wall_', 'stair_')):
            continue
        mask = (faces[:, :, 1].max(axis=1) > mesh.origin[1] + .08) & (faces[:, :, 1].min(axis=1) < mesh.origin[1] + 2.62)
        for face in faces[mask]:
            if footprint.intersects(Polygon(face[:, (0, 2)]).convex_hull):
                return False
    return True


def _endpoints(part):
    t = np.asarray(part['transform'])
    return np.asarray([t[4:] - 1.16 * t[2:4], t[4:] + 1.16 * t[2:4]])


def _valid_beam(roof, beam):
    bounds = np.asarray(beam.get('local_bounds_m', []))
    if beam['name'] != BEAM or bounds.shape != (6,):
        return False
    if not np.allclose(bounds, BEAM_BOUNDS, atol=.02, rtol=0):
        return False
    t = np.asarray(beam['transform'])
    if t.shape != (6,) or not np.isfinite(np.r_[t, beam['origin_height_m']]).all():
        return False
    if np.linalg.norm(t[:2]) > .04 or abs(beam['origin_height_m'] - roof['origin_height_m'] + .05) > .12:
        return False
    return True


def _matches(roof, beam, posts):
    if not _valid_beam(roof, beam):
        return False
    ends = _endpoints(beam)
    wanted = np.asarray([post['transform'][4:] for post in posts])
    direct = np.linalg.norm(ends - wanted, axis=1)
    reverse = np.linalg.norm(ends[::-1] - wanted, axis=1)
    if min(max(direct), max(reverse)) >= .35:
        return False
    shape = LineString(ends).buffer(WIDTH/2, cap_style='flat')
    mesh = Mesh(roof)
    return all(shape.intersects(_post_shape(mesh, post)) for post in posts)


def crossbars(roof, posts, nearby):
    result = []
    for indices in ((0, 2), (1, 3)):
        pair = [posts[i] for i in indices]
        found = [p for p in nearby if _matches(roof, p, pair)]
        if len(found) != 1:
            return None
        result.append(found[0])
    return result if result[0]['key'] != result[1]['key'] else None


def _volumes(parts, ground):
    posts, beams = parts[1:5], parts[5:]
    mesh = Mesh(parts[0])
    volumes = []
    for i, post in enumerate(posts):
        shape = _post_shape(mesh, post)
        top = beams[i % 2]['origin_height_m']
        volumes.append((shape, ground[i] - .03, top))
    for beam in beams:
        shape = LineString(_endpoints(beam)).buffer(WIDTH/2, cap_style='flat')
        top = beam['origin_height_m']
        volumes.append((shape, top - WIDTH/2, top + WIDTH/2))
    return volumes


def _volume_clear(volume, layers):
    shape, bottom, top = volume
    low = np.asarray(shape.bounds[:2]); high = np.asarray(shape.bounds[2:])
    for name, faces in layers.items():
        if not name.startswith(('wall_', 'stair_', 'yard_', 'deck_', 'slab_', 'balcony_', 'rock_')):
            continue
        xy = faces[:, :, (0, 2)]
        hit = np.all((xy.max(1) >= low) & (xy.min(1) <= high), axis=1)
        hit &= (faces[:, :, 1].max(1) > bottom) & (faces[:, :, 1].min(1) < top)
        for face in faces[hit]:
            if shape.intersects(MultiPoint(face[:, (0, 2)]).convex_hull):
                return False
    return True


def _post_xy(mesh, post):
    point = np.asarray(post['transform'][4:]) - mesh.origin[(0, 2),]
    return point @ np.linalg.inv(mesh.basis[np.ix_([0, 2], [0, 2])])


def _post_shape(mesh, post):
    x, z = _post_xy(mesh, post)
    corners = mesh.world([(x+dx, 0, z+dz) for dx, dz in
                          [(-WIDTH/2, -WIDTH/2), (WIDTH/2, -WIDTH/2),
                           (WIDTH/2, WIDTH/2), (-WIDTH/2, WIDTH/2)]])
    return Polygon(corners[:, (0, 2)])


def _mesh(parts, ground):
    mesh = Mesh(parts[0])
    inverse = np.linalg.inv(mesh.basis)
    beams = parts[5:]
    for i, post in enumerate(parts[1:5]):
        x, z = _post_xy(mesh, post)
        top = beams[i % 2]['origin_height_m'] - mesh.origin[1]
        mesh.box((x-WIDTH/2, ground[i]-mesh.origin[1]-.03, z-WIDTH/2),
                 (x+WIDTH/2, top, z+WIDTH/2))
    for beam in beams:
        points = np.column_stack((_endpoints(beam)[:, 0],
                                  np.full(2, beam['origin_height_m']), _endpoints(beam)[:, 1]))
        start, end = (points - mesh.origin) @ inverse
        mesh.beam(start, end, WIDTH)
    return mesh.faces('wall_0')


def build(parts, layers, field):
    posts = np.asarray([p['transform'][4:] for p in parts[1:5]])
    ground = np.asarray(field.sample(posts[:, 0], posts[:, 1], raw=False))
    if ground.shape != (4,) or not np.isfinite(ground).all():
        return None
    if not all(_volume_clear(volume, layers) for volume in _volumes(parts, ground)):
        return None
    return _mesh(parts, ground)

"""Restore surveyed Deston road bridge decks without filling their openings."""
import numpy as np
from shapely import union_all
from shapely.affinity import affine_transform
from shapely.geometry import Point, Polygon, box

from forms import Mesh, prism

TRANSITION = 'Kiki_Bridge_16m_Transition_01'
NO_RAILS = 'Kiki_Bridge_16m_NoRails_01'
OFFSET_LEFT = 'Kiki_Bridge_32m_NoRails_Off_L_S'
OFFSET_RIGHT = 'Kiki_Bridge_32m_NoRails_Off_R_S'
OFFSET_OTHER = 'Kiki_Bridge_32m_NoRails_Off_L_S_O'
EXTRA_NAMES = frozenset({NO_RAILS, OFFSET_LEFT, OFFSET_RIGHT, OFFSET_OTHER})
OFFSET_BOUNDS = {
    OFFSET_LEFT: [-3.64, -17.05, -3.61, 53.14, 5.47, .29],
    OFFSET_RIGHT: [-53.14, -17.05, -3.61, 3.64, 5.47, .29],
    OFFSET_OTHER: [-16., -5.47, -4.2, 40.38, 17.05, .29],
}
OFFSET_SITES = {
    OFFSET_LEFT: ((-.651, -.756, .758, -.653, 7065.65, 4652.19),
                  (-.073, .997, -.997, -.073, 7182.54, 4950.45),
                  (-.995, -.098, .098, -.995, 6209.42, 5546.42),
                  (.977, -.215, .215, .977, 6535.88, 5503.93)),
    OFFSET_RIGHT: ((0., .997, -1., 0., 6019.25, 4134.01),
                   (.221, -.975, .975, .221, 7155.16, 5011.79),
                   (.651, .756, -.758, .653, 7074.3, 4644.6),
                   (-.819, -.574, .574, -.819, 5600.1, 4298.96),
                   (-.978, .211, -.211, -.978, 6521.48, 5518.48)),
    OFFSET_OTHER: ((-.995, -.098, .098, -.995, 6196.26, 5533.68),),
}
TRANSITION_BOUNDS = [0., -8.91, -3.61, 16., 8.91, .29]
NO_RAILS_BOUNDS = [0., -5.43, -3.61, 16., 5.43, .29]
NO_RAILS_SITES = ((5366.35, 1059.8), (5390.87, 1072.36), (5342.86, 1047.05))
OVERLAPPING_SITES = ((5600.1, 4298.96), (6535.88, 5503.93), (6521.48, 5518.48))
DECK_DEPTH = .30
JOINT_OVERLAP = .03
SURFACE_TOLERANCE = .6
ROAD_CLEARANCE = 2.5
STATIONS = ((0., 5.43), (3.2, 5.75), (6.4, 6.32), (9.6, 7.07), (16., 8.91))


def _transform(part):
    try:
        values = np.asarray(part['transform'], dtype=float)
        if values.shape != (6,) or not np.isfinite(values).all():
            return False
        basis = values[:4].reshape(2, 2)
        scale = np.linalg.norm(basis, axis=1)
        return bool(min(scale) >= .5 and max(scale) <= 2. and
                    abs(np.dot(*basis) / np.prod(scale)) < .04 and
                    np.linalg.det(basis) > 0)
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    return bool(slug == 'deston' and len(parts) == 1 and
                parts[0].get('name') == TRANSITION and _transform(parts[0]))


def _valid(part, bounds):
    try:
        height = float(part['origin_height_m'])
        return bool(_transform(part) and np.isfinite(height)
                    and np.allclose(part['local_bounds_m'], bounds, atol=.03, rtol=0))
    except (KeyError, TypeError, ValueError):
        return False


def _surface(mesh, top, field):
    if field is None:
        return False
    for east, _, south in mesh.world([(x, 0., 0.) for x in (2., 8., 14.)]):
        height = field.sample(east, south, raw=True)
        if not np.isfinite(height) or abs(height - (mesh.origin[1] + top)) > SURFACE_TOLERANCE:
            return False
    return True


def _entrance(mesh, top, field):
    east, _, south = mesh.world([(0., 0., 0.)])[0]
    surface = field.sample(east, south, raw=True)
    return bool(np.isfinite(surface) and abs(surface - mesh.origin[1] - top) <= 2.)


def _panel(mesh, start, end, *, top):
    x, width = start
    end_x, end_width = end
    mesh.panel([(x, top-DECK_DEPTH, -width), (end_x, top-DECK_DEPTH, -end_width),
                (end_x, top-DECK_DEPTH, end_width), (x, top-DECK_DEPTH, width)],
               DECK_DEPTH, role='deck')


def build(parts, old, field):
    if not old or not matches('deston', parts) or not _valid(parts[0], TRANSITION_BOUNDS):
        return None
    mesh = Mesh(parts[0])
    top = TRANSITION_BOUNDS[5]
    if not _surface(mesh, top, field) or not _entrance(mesh, top, field):
        return None
    for start, end in zip(STATIONS, STATIONS[1:]):
        _panel(mesh, start, end, top=top)
    return {'deck_0': mesh.faces('deck_0')}


def _offset_outline(part, mesh):
    try:
        ring = max(part['outlines'], key=len)
        world = np.array([(x, mesh.origin[1], z) for x, z in ring])
        local = (world - mesh.origin) @ np.linalg.inv(mesh.basis)
        poly = Polygon(local[:, (0, 2)])
        bounds = np.asarray(part['local_bounds_m'])[[0, 1, 3, 4]]
        if not poly.is_valid or poly.area < 100 or not np.allclose(poly.bounds, bounds, atol=.1):
            return None
        return poly
    except (KeyError, TypeError, ValueError):
        return None


def _offset_surface(mesh, poly, field, *, top):
    if field is None:
        return False
    left, near, right, far = poly.bounds
    points = [(x, z) for x in np.arange(left+4, right-3, 8)
              for z in np.arange(near+2, far-1, 4)
              if poly.contains(Point(x, z)) and poly.boundary.distance(Point(x, z)) > 1]
    if len(points) < 5:
        return False
    good = 0
    for east, _, south in mesh.world([(x, 0., z) for x, z in points]):
        sample = field.sample(east, south, raw=True)
        good += bool(np.isfinite(sample) and abs(sample - mesh.origin[1] - top) <= SURFACE_TOLERANCE)
    return good / len(points) >= .85


def _restore_offset(part, layers, field):
    name = part.get('name')
    if name not in OFFSET_BOUNDS or not _valid(part, OFFSET_BOUNDS[name]):
        return None
    if not any(np.allclose(part['transform'], site, atol=.01, rtol=0) for site in OFFSET_SITES[name]):
        return None
    mesh = Mesh(part)
    poly = _offset_outline(part, mesh)
    top = OFFSET_BOUNDS[name][5]
    if poly is None or not _offset_surface(mesh, poly, field, top=top):
        return None
    interior = poly.buffer(-1.)
    if any(np.linalg.norm(mesh.origin[[0, 2]] - site) < .1 for site in OVERLAPPING_SITES):
        interior = Polygon()
    covered = _coverage(mesh, layers, poly, top=top, tolerance=.045, middle=interior,
                        clearance=ROAD_CLEARANCE)
    if covered is None:
        return None
    return _extrude_plan(mesh, poly.difference(covered), top=top)



def _above(triangle, height):
    """Clip a triangle against a horizontal plane before projecting it."""
    result = []
    for a, b in zip(triangle, np.roll(triangle, -1, axis=0)):
        if a[1] >= height:
            result.append(a)
        if (a[1] >= height) != (b[1] >= height):
            result.append(a + (b-a) * ((height-a[1]) / (b[1]-a[1])))
    return np.asarray(result)


def _coverage_triangle(triangle, name, footprint, *, height, tolerance, middle):
    flat_deck = name.startswith('deck_') and np.max(np.abs(triangle[:, 1] - height)) < tolerance
    if name == 'Ground':
        points = _above(triangle, height - .01)
    elif flat_deck:
        points = triangle
    else:
        points = _above(triangle, height - DECK_DEPTH + .01)
    if len(points) < 3:
        return None
    overlap = Polygon(points[:, (0, 2)]).intersection(footprint)
    if overlap.area < 1e-6:
        return None
    if name == 'Ground':
        return overlap
    if flat_deck:
        return overlap if overlap.intersection(middle).area < .1 else False
    return False if overlap.area > .1 else None


def _coverage(mesh, layers, footprint, *, top, tolerance=.015, middle=None, clearance=.05):
    if middle is None:
        middle = box(1., -100., 15., 100.)
    left, near, right, far = footprint.bounds
    corners = mesh.world([(x, 0., z) for x in (left, right) for z in (near, far)])
    low, high = corners.min(axis=0), corners.max(axis=0)
    inv = np.linalg.inv(mesh.basis)
    covered = []
    for name, faces in layers.items():
        if not len(faces):
            continue
        lo, hi = faces.min(axis=1), faces.max(axis=1)
        selected = ((hi[:, 0] >= low[0]) & (lo[:, 0] <= high[0]) &
                    (hi[:, 2] >= low[2]) & (lo[:, 2] <= high[2]) &
                    (hi[:, 1] >= mesh.origin[1] + top - DECK_DEPTH) &
                    (lo[:, 1] <= mesh.origin[1] + top + clearance))
        for face in faces[selected]:
            local = (face - mesh.origin) @ inv
            piece = _coverage_triangle(local, name, footprint, height=top, tolerance=tolerance, middle=middle)
            if piece is False:
                return None
            if piece is not None:
                covered.append(piece)
    return union_all(covered)


def _straight_deck(mesh, layers, *, top):
    outline = box(-JOINT_OVERLAP, -5.43, 16. + JOINT_OVERLAP, 5.43)
    covered = _coverage(mesh, layers, outline, top=top)
    if covered is None:
        return None
    return _extrude_plan(mesh, outline.difference(covered), top=top)


def _extrude_plan(mesh, missing, *, top):
    a, b, c, d = mesh.basis[0, 0], mesh.basis[0, 2], mesh.basis[2, 0], mesh.basis[2, 2]
    plan = affine_transform(missing, (a, c, b, d, mesh.origin[0], mesh.origin[2]))
    triangles = prism(plan, bottom=mesh.origin[1] + top - DECK_DEPTH, top=mesh.origin[1] + top)
    return {'deck_0': triangles} if len(triangles) else None

def restore(part, layers, field):
    if part.get('name') != NO_RAILS:
        return _restore_offset(part, layers, field)
    if not _valid(part, NO_RAILS_BOUNDS):
        return None
    if not any(np.linalg.norm(np.asarray(part['transform'][4:]) - site) < .1
               for site in NO_RAILS_SITES):
        return None
    mesh = Mesh(part)
    top = NO_RAILS_BOUNDS[5]
    if not _surface(mesh, top, field):
        return None
    return _straight_deck(mesh, layers, top=top)

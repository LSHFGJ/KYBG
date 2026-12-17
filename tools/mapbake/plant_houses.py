"""Conservative curved roofs for reviewed greenhouse source families."""
import math
import numpy as np
from forms import Mesh

TAEGO = 'SM_Tiger_HS_Vinylhouse_02'
VIKENDI = 'SM_VK_HS_M_Greenhouses_01b'
# Edge drops reflect the lower quantiles of the sampled DSM near the eaves.
DROP = {TAEGO: 1.0, VIKENDI: 1.2}
SEGMENTS = 8
THICKNESS = .08
EPS = 1e-7


def _rigid(t):
    a, b, c, d = t[:4]
    return (abs(a*a+b*b-1) < .003 and abs(c*c+d*d-1) < .003
            and abs(a*c+b*d) < .003 and a*d-b*c > .997)


def matches(slug, parts):
    if not parts:
        return False
    names = [p['name'] for p in parts]
    if slug == 'vikendi':
        return names == [VIKENDI] and _rigid(parts[0]['transform'])
    if slug != 'taego' or names != [TAEGO, TAEGO]:
        return False
    a, b = (p['transform'] for p in parts)
    return (_rigid(a) and _rigid(b) and
            max(abs(a[i]+b[i]) for i in range(4)) < .003 and
            math.dist(a[4:], b[4:]) < .02)


def _clip(poly, signed):
    if not len(poly):
        return []
    out = []
    previous = poly[-1]
    last = signed(previous)
    for point in poly:
        value = signed(point)
        if (value >= 0) != (last >= 0):
            out.append(previous + (point-previous) * (last/(last-value)))
        if value >= 0:
            out.append(point)
        previous, last = point, value
    return out


def _roofline(x, width, peak, *, drop):
    return peak - drop * min(abs(x)/width, 1)**2


def _nondegenerate(triangles):
    values = np.asarray(triangles, dtype='<f4').reshape(-1, 3, 3)
    area = np.cross(values[:, 1]-values[:, 0], values[:, 2]-values[:, 0])
    return values[np.any(area != 0, axis=1)]


def _fan(poly, mesh):
    for i in range(1, len(poly)-1):
        world = mesh.world([poly[0], poly[i], poly[i+1]])
        if np.linalg.norm(np.cross(world[1]-world[0], world[2]-world[0])) > EPS:
            yield world


def _wall_faces(triangles, mesh, width, *, peak, drop):
    inverse = np.linalg.inv(mesh.basis)
    result = []
    edges = np.linspace(-width, width, SEGMENTS+1)
    local_all = (triangles.astype(float) - mesh.origin) @ inverse
    edges = np.unique(np.r_[min(-width, local_all[:, :, 0].min()), edges,
                            max(width, local_all[:, :, 0].max())])
    for local in local_all:
        for left, right in zip(edges[:-1], edges[1:]):
            poly = _clip(list(local), lambda p: p[0]-left)
            poly = _clip(poly, lambda p: right-p[0])
            h0 = _roofline(left, width, peak, drop=drop)
            h1 = _roofline(right, width, peak, drop=drop)
            slope = (h1-h0)/(right-left)
            poly = _clip(poly, lambda p: h0+slope*(p[0]-left)-p[1])
            result.extend(_fan(poly, mesh))
    return _nondegenerate(result)


def _roof(mesh, part, drop):
    left, z0, _, right, z1, peak = part['local_bounds_m']
    width = max(abs(left), abs(right))
    for x0, x1 in zip(np.linspace(left, right, SEGMENTS+1)[:-1],
                      np.linspace(left, right, SEGMENTS+1)[1:]):
        h0, h1 = (_roofline(x, width, peak, drop=drop)-THICKNESS for x in (x0, x1))
        mesh.panel([(x0, h0, z0), (x1, h1, z0),
                    (x1, h1, z1), (x0, h0, z1)], THICKNESS)


def _validate(parts, name):
    expected = {TAEGO: (3.46, 8.42, 3.47), VIKENDI: (3.12, 3.44, 5.08)}[name]
    for part in parts:
        x0, z0, _, x1, z1, top = part['local_bounds_m']
        measured = (max(abs(x0), abs(x1)), z1-z0, top)
        if max(abs(a-b) for a, b in zip(measured, expected)) > .06:
            raise ValueError('unexpected source dimensions')
    if any(abs(p['origin_height_m']-parts[0]['origin_height_m']) > .02 for p in parts):
        raise ValueError('inconsistent source heights')


def build(parts, old):
    """Replace the roof and trim upper walls while retaining all other layers."""
    name = parts[0]['name']
    if not matches('taego' if name == TAEGO else 'vikendi', parts):
        raise ValueError('unsupported greenhouse family')
    if 'roof_0' not in old or 'wall_0' not in old:
        raise ValueError('missing original roof or wall')
    mesh = Mesh(parts[0])
    left, _, _, right, _, peak = parts[0]['local_bounds_m']
    width = max(abs(left), abs(right))
    _validate(parts, name)
    walls = _wall_faces(old['wall_0'], mesh, width, peak=peak-THICKNESS, drop=DROP[name])
    roofs = []
    for part in parts:
        item = Mesh(part)
        _roof(item, part, DROP[name])
        roofs.append(item.faces('roof_0'))
    roof = _nondegenerate(np.concatenate(roofs))
    if not len(walls) or not len(roof):
        raise ValueError('empty replacement mesh')
    return {**old, 'wall_0': walls, 'roof_0': roof}

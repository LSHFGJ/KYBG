"""Replace the merged cap of one surveyed Miramar four-silo family."""
from collections import Counter

import numpy as np

from forms import Mesh
from survey import heights

GROUND = 'SilverMsilo_Ground'
SHORT = 'SilverMsilo_e'
TALL = 'SilverMsilo_f'
BEAM = 'SM_Lynx_SilverM_MetalBeam_'
SIGNATURE = {GROUND: 1, SHORT: 2, TALL: 2, BEAM + 'a': 4, BEAM + 'b': 17,
             BEAM + 'b_No_under': 2, BEAM + 'c': 16}
OFFSETS = {SHORT: [(-9.71, 1.11), (4.21, -13.71)],
           TALL: [(5.45, 1.96), (2.8, 17.63)]}
BOUNDS = {SHORT: [-6.05, -6.05, 0, 6.05, 6.05, 5.12],
          TALL: [-6.05, -6.05, 0, 6.05, 6.05, 8.79],
          GROUND: [-15.76, -24.3, -3, 15.83, 24.21, 1.38]}
SEGMENTS = 32
OUTER_RADIUS = 6.0
INNER_RADIUS = 5.90
ROOF_TRIANGLES = 80


def _positions(parts, name, transform):
    loc = []
    basis = transform[:4].reshape(2, 2)
    for part in parts:
        if part['name'] != name:
            continue
        trans = np.asarray(part['transform'], dtype=float)
        if trans.shape != (6,) or not np.isfinite(trans).all():
            return False
        if not np.allclose(trans[:4], transform[:4], atol=.01):
            return False
        loc.append((trans[4:] - transform[4:]) @ np.linalg.inv(basis))
    return all(min(np.linalg.norm(x - target) for x in loc) <= .15
               for target in OFFSETS[name])


def _layout(parts):
    ground = next(p for p in parts if p['name'] == GROUND)
    t = np.asarray(ground['transform'], dtype=float)
    if t.shape != (6,) or not np.isfinite(t).all():
        return False
    basis = t[:4].reshape(2, 2)
    if not np.allclose(basis @ basis.T, np.eye(2), atol=.01):
        return False
    return all(_positions(parts, name, t) for name in OFFSETS)


def matches(slug, parts):
    if slug != 'miramar' or Counter(p.get('name') for p in parts) != SIGNATURE:
        return False
    try:
        return bool(_layout(parts))
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return False


def _valid_parts(parts):
    for p in parts:
        if p['name'] in BOUNDS:
            if (not np.allclose(p['local_bounds_m'], BOUNDS[p['name']], atol=.02)
                    or not np.isfinite(p['origin_height_m'])):
                return False
    ground = next(p for p in parts if p['name'] == GROUND)
    silos = [p for p in parts if p['name'] in OFFSETS]
    return all(3.5 < p['origin_height_m'] - ground['origin_height_m'] < 4.6 for p in silos)


def _roof_covers(silos, roof):
    peak = max(p['origin_height_m'] + BOUNDS[p['name']][5] for p in silos)
    if not (np.isfinite(roof).all() and abs(float(roof[:, :, 1].max()) - peak) < .06
            and .25 < np.ptp(roof[:, :, 1]) < .4):
        return False
    points = np.asarray([p['transform'][4:] for p in silos])
    points = np.vstack((points, points.mean(axis=0)))
    return bool(np.all(np.abs(heights(roof, points) - peak) < .06))


def _valid_source(parts, old):
    roofs = [k for k, v in old.items() if k.startswith('roof_') and len(v)]
    if roofs != ['roof_6'] or old['roof_6'].shape != (ROOF_TRIANGLES, 3, 3):
        return False
    if not _valid_parts(parts):
        return False
    silos = [p for p in parts if p['name'] in OFFSETS]
    return _roof_covers(silos, old['roof_6'])


def _cap(part):
    mesh = Mesh(part)
    y = part['local_bounds_m'][5]
    angles = np.arange(SEGMENTS + 1) * (2 * np.pi / SEGMENTS)
    ring = np.column_stack((np.cos(angles), np.sin(angles)))
    def point(v, radius):
        return (v[0] * radius, y, v[1] * radius)
    for a, b in zip(ring[:-1], ring[1:]):
        outer_a, outer_b = point(a, OUTER_RADIUS), point(b, OUTER_RADIUS)
        if part['name'] == SHORT:
            mesh.triangle([(0, y, 0), outer_b, outer_a], role='roof')
        else:
            inner_a, inner_b = point(a, INNER_RADIUS), point(b, INNER_RADIUS)
            mesh.triangle([inner_a, outer_b, outer_a], role='roof')
            mesh.triangle([inner_a, inner_b, outer_b], role='roof')
    return mesh.faces('roof_0')


def build(parts, old, field):
    try:
        if not matches('miramar', parts) or not _valid_source(parts, old):
            return None
        roofs = [_cap(p) for p in parts if p['name'] in OFFSETS]
        return {**{k: v for k, v in old.items() if k != 'roof_6'},
                'roof_0': np.concatenate(roofs).astype('<f4')}
    except (KeyError, TypeError, ValueError, IndexError):
        return None

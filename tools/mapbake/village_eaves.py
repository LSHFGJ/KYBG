"""Recover two surveyed Miramar roofs lost to a merged canopy group."""
import numpy as np
from engine.roofs import build_roofs
from forms import Mesh
import hangar_roofs

HOUSE = 'SM_MIR_Village_Building_03_2S'
CANOPY = hangar_roofs.MODEL
BOUNDS = [-4.89, -3.38, -4.3, 4.94, 3.36, 7.73]
SITES = {
    '4_12/b/3': ('4_12/b/1', [0.999, -0.038, 0.038, 0.999, 1197.47, 3289.6], 136.41,
                 [1., 0., 0., 1., 1198.36, 3284.43], 136.45),
    '13_29/b/107': ('13_29/b/694', [-0.94, -0.342, 0.342, -0.94, 3553.96, 7548.32], -12.1,
                    [-0.94, -0.342, 0.342, -0.94, 3551.29, 7552.72], -11.82),
}


def _site_matches(house, canopy):
    key, frame, height, other_frame, other_height = SITES[house['key']]
    return bool(canopy['key'] == key and
                np.allclose(house['transform'], frame, atol=.002, rtol=0) and
                abs(house['origin_height_m'] - height) < .02 and
                np.allclose(canopy['transform'], other_frame, atol=.002, rtol=0) and
                abs(canopy['origin_height_m'] - other_height) < .02)


def matches(slug, parts):
    if slug != 'miramar' or len(parts) != 2:
        return False
    try:
        house = next(p for p in parts if p['name'] == HOUSE)
        canopy = next(p for p in parts if p['name'] == CANOPY)
        return _site_matches(house, canopy)
    except (KeyError, StopIteration, TypeError, ValueError):
        return False


def _old_roof(old, house, canopy):
    roofs = [(k, v) for k, v in old.items() if k.startswith('roof_') and len(v)]
    if len(roofs) != 1:
        return None
    name, faces = roofs[0]
    if faces.shape != (6, 3, 3) or not np.isfinite(faces).all():
        return None
    low = canopy['origin_height_m'] + hangar_roofs.BOUNDS[2]
    high = house['origin_height_m'] + BOUNDS[5]
    heights = faces[:, :, 1]
    if not (abs(float(heights.min())-low) < .04 and abs(float(heights.max())-high) < .04):
        return None
    transform = np.asarray(canopy['transform'])
    local = (faces[:, :, [0, 2]] - transform[4:]) @ np.linalg.inv(transform[:4].reshape(2, 2))
    expected = np.array(hangar_roofs.BOUNDS)[[0, 1, 3, 4]]
    actual = np.r_[local.min(axis=(0, 1)), local.max(axis=(0, 1))]
    if not np.allclose(actual, expected, atol=.04, rtol=0):
        return None
    return name


def _house_roof(house):
    points = np.concatenate([np.asarray(r) for r in house['outlines']])
    low, high = points.min(axis=0)-1, points.max(axis=0)+1
    data = {'instances': [house], 'bounds_m': [*low, *high]}
    nodes = build_roofs(data, groups=[{'id': 'house', 'parts': [house]}])['nodes']
    if len(nodes) != 1 or nodes[0]['meta']['shape'] != 'flat':
        return None
    mesh = nodes[0]['mesh']
    faces = np.asarray(mesh.positions)[mesh.indices].reshape(-1, 3, 3).astype('<f4')
    peak = house['origin_height_m'] + BOUNDS[5]
    if not len(faces) or not np.isfinite(faces).all() or np.max(abs(faces[:, :, 1]-peak)) > .35:
        return None
    return faces


def _build_roofs(house, canopy, old):
    if not np.allclose(house['local_bounds_m'], BOUNDS, atol=.02, rtol=0):
        return None
    name = _old_roof(old, house, canopy)
    outline = hangar_roofs._projection(canopy)
    roof = _house_roof(house)
    if name is None or outline is None or roof is None:
        return None
    mesh = Mesh(canopy)
    mesh.panel([(x, hangar_roofs.BOUNDS[5] - hangar_roofs.THICKNESS, z)
                for x, z in outline], hangar_roofs.THICKNESS)
    return {**old, name: np.concatenate((roof, mesh.faces('roof_0')))}


def build(parts, old, field):
    if not matches('miramar', parts) or not old:
        return None
    try:
        house = next(p for p in parts if p['name'] == HOUSE)
        canopy = next(p for p in parts if p['name'] == CANOPY)
        return _build_roofs(house, canopy, old)
    except (KeyError, TypeError, ValueError, np.linalg.LinAlgError):
        return None

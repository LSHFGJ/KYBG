"""Split the reviewed Deston hydro dam family before inferring buildings."""
from collections import Counter, defaultdict
import math

import numpy as np
from engine.envelopes import build_upper_envelopes
from engine.roofs import build_roofs
from engine.walls import build_buildings
from tiled_pipeline import architecture
from tiled_pipeline.export import indexed

DAM = {f'Kiki_Dam0{i}' for i in range(1, 8)} | {'Kiki_Dam_bridge'}
COUNTS = {name: 1 for name in DAM}
COUNTS.update({
    'SM_Kiki_HydroSubstation_02': 36, 'Kiki_ElevatorShaft_02': 20,
    'SM_Kiki_HydroSubstation_01': 16, 'SM_Kiki_SolarPowerStreedLight': 14,
    'SM_AscenderMountRoof': 6, 'Kiki_Savage_ShipRamp': 5,
    'Heaven_SteelCoil_01': 4, 'SM_Heaven_Concrete_Cover_06': 4,
    'Kiki_ElevatorShaft_01': 4, 'SM_Kiki_HydroDamGenerator_01': 3,
    'Kiki_Ascender_Tarp': 2, 'SM_CoolingTowerBase_01': 2, 'Kiki_Windmill_B': 2,
    'SM_Heaven_Concrete_Cover_04': 2, 'SM_Tiger_FishingPlace_Commercial02_Platform': 2,
    'SM_Forklift_Extended': 2, 'SM_Kiki_HydroDamGenerator_02': 2,
    'SM_Heaven_Concrete_Cover_03': 1, 'Desert_GateFarm_Body_01_': 1,
    'PropaneTank': 1, 'SM_HVACUnit_04': 1, 'Desert_MetalWindmill_01_Blades_ANIM': 1,
})


def matches(slug, parts):
    if slug != 'deston' or Counter(p.get('name') for p in parts) != COUNTS:
        return False
    try:
        for part in parts:
            t = part['transform']
            if len(t) != 6 or not all(math.isfinite(v) for v in t):
                return False
            if not (2250 < t[4] < 2460 and 4680 < t[5] < 4890):
                return False
        anchors = [p['transform'][4:] for p in parts if p['name'] in DAM]
        return all(math.dist(a, (2381.89, 4827.88)) < .15 for a in anchors)
    except (KeyError, TypeError, ValueError):
        return False


def _build_group(parts, field):
    data = {'instances': parts, 'bounds_m': [2100, 4500, 2600, 5000], 'doors': []}
    body = build_buildings(data, terrain_height=field.sample)
    groups, nodes = body['groups'], body['nodes']
    nodes.extend(build_upper_envelopes(groups, nodes))
    nodes.extend(build_roofs(data, groups=groups)['nodes'])
    batches, _ = architecture.batches({'groups': groups, 'nodes': nodes}, field)
    result = {}
    for (role, level), faces in batches.items():
        mesh = indexed(faces)
        if len(mesh['indices']):
            result[f'{role}_{level}'] = mesh['POSITION'][mesh['indices']].reshape(-1, 3, 3)
    return result


def build(parts, old, field):
    if not matches('deston', parts):
        raise ValueError('unsupported dam group')
    if not isinstance(old, dict) or not old:
        raise ValueError('missing original group layers')
    by_structure = [[p] for p in parts if p['name'] in DAM]
    by_structure.append([p for p in parts if p['name'] not in DAM])
    layers = defaultdict(list)
    for group in by_structure:
        replacement = _build_group(group, field)
        if not replacement:
            raise ValueError('empty dam component')
        for name, faces in replacement.items():
            layers[name].append(faces)
    result = {}
    for name, arrays in layers.items():
        faces = np.concatenate(arrays).astype('<f4')
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        faces = faces[np.isfinite(faces).all(axis=(1, 2)) & (area > 0)]
        if len(faces):
            result[name] = faces
    if not result:
        raise ValueError('empty dam reconstruction')
    return result

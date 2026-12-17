"""Recover selected gables from paired roof projections and placed trim."""
from dataclasses import dataclass
import numpy as np

from forms import Mesh


@dataclass(frozen=True)
class Gable:
    slug: str
    # Axis across the ridge (x or z), two eaves and the ridge, in local metres.
    section: tuple
    rise: float
    companions: tuple = ()


# The projected facets constrain the alignment and width. Height is an
# estimate using placed trim where available, with a conservative drop on
# models with no vertical reference between the upper cut and the peak.
PROFILES = {
    "SM_Baltic_HS_Warehouse_02": Gable("erangel", (1, -8.1, 0, 7.72), 1.95,
        ("SM_Baltic_HS_Warehouse_02_Platform_01", "SM_Baltic_Roof_Sheet_")),
    "SM_Tiger_Town_Warehouse_02": Gable("taego", (1, -7.48, 0, 7.48), 2.7),
    "SM_Tiger_HS_Storehouse_02": Gable("taego", (1, -5.09, 0, 5.09), 1.9,
        ("SM_Tiger_HS_Storehouse_roof_",)),
    "SM_Tiger_HS_Storehouse_03": Gable("taego", (1, -3.51, 0, 3.51), 1.3,
        ("SM_Tiger_HS_Storehouse_roof_",)),
    "SM_VK_HS_Residential_06": Gable("vikendi", (0, -4.09, .08, 4.82), 1.69,
        ("DO_Roof_Trim03", "SM_VK_HS_Residential_06_Roofdeco")),
    "SM_VK_HS_M_Barn_03": Gable("vikendi", (0, -5.95, 0, 6.04), 5.55,
        ("DO_Roof_Trim02", "SM_DO_CoveredWoodStack")),
    "SM_DO_Town_Warehouse_02": Gable("vikendi", (0, -6.22, .28, 6.78), 2.25, ("SM_DO_Rack_01",)),
    "PF_Kiki_Shed_03": Gable("deston", (1, -4.24, .2, 4.63), 1.55),
    "SM_NE_General_Warehouse_03_L": Gable("rondo", (1, -7.7, 0, 7.7), 2.55),
    "SM_RD_General_Warehouse_01_01": Gable("rondo", (1, -9.46, -4.5, .46), 1.7,
        ("SM_RO_UnderGround_01", "SM_RO_UnderGround_02", "SM_Tiger_School_Gym_Roof_Tiles_03")),
}
MAX_CAP_DEPTH = .65
MIN_CLEARANCE = 2.1
EDGE_TOLERANCE = .04
SHORT_HALL = "SM_RD_General_Warehouse_01_01"
HOME = "SM_VK_HS_Residential_06"
PROJECTION_LIMITS = {SHORT_HALL: (-9.1, 9.1), HOME: (-7.14, 6.84),
                     "SM_DO_Town_Warehouse_02": (-15.89, 15.84)}


def matches(slug, parts):
    bodies = [p for p in parts if p["name"] in PROFILES]
    if len(bodies) != 1:
        return False
    body = bodies[0]
    profile = PROFILES[body["name"]]
    if slug != profile.slug or any(not p["name"].startswith(profile.companions)
                                   for p in parts if p is not body):
        return False
    a, b, c, d, _, _ = body["transform"]
    return abs(a*d-b*c-1) < .025


def _clip(triangles, distances):
    """Keep the inside of a plane. Subdivide boundary triangles in winding order."""
    inside = distances >= 0
    keep = inside.all(axis=1)
    cut = inside.any(axis=1) & ~keep
    result = []
    for tri, dist in zip(triangles[cut], distances[cut]):
        ring = []
        for i in range(3):
            a, b = dist[i-1], dist[i]
            if (a >= 0) != (b >= 0):
                ring.append(tri[i-1] + (tri[i]-tri[i-1]) * (a/(a-b)))
            if b >= 0:
                ring.append(tri[i])
        for j in range(1, len(ring)-1):
            result.append([ring[0], ring[j], ring[j+1]])
    return np.concatenate([triangles[keep], np.array(result).reshape(-1, 3, 3)])


def _clean(triangles):
    values = triangles.astype("<f4")
    a, b, c = values.transpose(1, 0, 2)
    return values[np.linalg.norm(np.cross(b-a, c-a), axis=1) > 1e-6]


def _split_eave(triangles, distances):
    cut = (distances.min(1) < 0) & (distances.max(1) > 0)
    return np.concatenate([triangles[~cut], _clip(triangles[cut], distances[cut]),
                           _clip(triangles[cut], -distances[cut])])


def _panels(part, section, *, rise, peak):
    # A basement extends 14 m past one Rondo hall. The projected sheets
    # bound the cap independently of both the basement and adjacent props.
    mesh = Mesh(part)
    axis, left, ridge, right = section
    near, far = PROJECTION_LIMITS[part["name"]]
    height = peak - mesh.origin[1] - EDGE_TOLERANCE
    for side in (left, right):
        panel = np.array([(side, height-rise, near), (side, height-rise, far),
                          (ridge, height, far), (ridge, height, near)])
        if (side < ridge) != bool(axis):
            panel = panel[::-1]
        mesh.panel(panel[:, ::-1] if axis else panel, EDGE_TOLERANCE)
    return mesh.faces("roof_0")


def pitch(part, old, section, *, rise):
    axis, left, ridge, right = section
    mesh = Mesh(part)
    normal = np.linalg.inv(mesh.basis)[:, axis*2]
    layer, = [key for key in old if key.startswith("roof_")]
    cap = old[layer].astype(float)
    peak = cap[:, :, 1].max()
    def across(points):
        return (points - mesh.origin) @ normal - ridge
    slopes = (-rise/(ridge-left), rise/(right-ridge))
    halves = []
    for slope in slopes:
        half = _clip(cap, np.sign(slope)*across(cap))
        half = _split_eave(half, rise - slope*across(half))
        half[:, :, 1] -= np.minimum(rise, slope*across(half))
        halves.append(half)
    result = {**old, layer: _clean(np.concatenate(halves))}
    if part["name"] in PROJECTION_LIMITS:
        result[layer] = _panels(part, section, rise=rise, peak=peak)
    for key, faces in old.items():
        if not key.startswith("wall_"):
            continue
        wall = faces.astype(float)
        for slope in slopes:
            wall = _split_eave(wall, rise - slope*across(wall))
            drop = np.minimum(rise, slope*across(wall))
            wall = _clip(wall, peak - EDGE_TOLERANCE - drop - wall[:, :, 1])
        result[key] = _clean(wall)
    return {k: v for k, v in result.items() if len(v)}


def _end_caps(part, walls, peak):
    # Residential walls end at the eave. Close just the two open gables.
    mesh = Mesh(part)
    local = (walls.reshape(-1, 3) - mesh.origin) @ np.linalg.inv(mesh.basis)
    low = local[:, 1].max()
    upper = local[local[:, 1] >= low - .2]
    left, _, north = upper.min(axis=0)
    right, _, south = upper.max(axis=0)
    ridge = PROFILES[HOME].section[2]
    height = peak - part["origin_height_m"] - EDGE_TOLERANCE
    for z in (north, south):
        mesh.triangle([(left, low, z), (ridge, height, z), (right, low, z)])
    return mesh.faces("wall_0")


def build(parts, old):
    body = next(p for p in parts if p["name"] in PROFILES)
    spec = PROFILES[body["name"]]
    caps = [v[:, :, 1] for k, v in old.items() if k.startswith("roof_")]
    if len(caps) != 1 or np.ptp(caps[0]) > MAX_CAP_DEPTH:
        return None
    peak = float(caps[0].max())
    floor = max((float(v[:, :, 1].max()) for k, v in old.items()
                 if k.startswith("slab_")), default=peak)
    if peak - spec.rise - floor < MIN_CLEARANCE:
        return None
    result = pitch(body, old, spec.section, rise=spec.rise)
    if body["name"] == HOME and "wall_0" in result:
        result["wall_0"] = np.concatenate([result["wall_0"], _end_caps(body, old["wall_0"], peak)])
    return result

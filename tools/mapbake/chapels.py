"""Separate the Erangel church nave, octagonal drum and western spire."""
from collections import Counter

import numpy as np
from shapely import Polygon, box, union_all
from shapely.geometry.polygon import orient

from forms import Mesh, prism
from pitched import _split_eave


PREFIX = "SM_Baltic_Church_"
MAIN = PREFIX + "02"
WEST = PREFIX + "01_on01"
EAST = PREFIX + "01_on02"
WOOD = PREFIX + "RoofWooden_01"
SPIRE = PREFIX + "Topper_01"
PARTS = {MAIN: 1, WEST: 1, EAST: 1, WOOD: 1, SPIRE: 1,
         PREFIX + "WallSet_01": 3, PREFIX + "WallSet_02": 4,
         "SM_Baltic_Arches_01": 10, "SM_Baltic_ArchesColumns_01": 6}
# Leave the full stair opening (ends at -12.17) and the narrow adjoining lip.
LANDING = -12.10
RIDGE = 1.67  # Shared edge of the two long wooden roof facets.
THICKNESS = .20


def dome(parts):
    # The damaged domes are separate groups, absent from the original horizon.
    sites = {"11_12/b/261", "14_4/b/655", "21_9/b/1794"}
    return (len(parts) == 1 and parts[0]["name"] == "SM_Baltic_Dome_Broken_01"
            and parts[0].get("key") in sites)


# Relative pivots distinguish the repeated arches from a displaced or missing bay.
PIVOTS = {
    PREFIX + "WallSet_01": [(-16.33, 7.64, -1.15), (-16.33, 7.70, 4.06), (-13.82, 7.66, 1.45)],
    PREFIX + "WallSet_02": [(-19.37, -.82, 1.34), (-19.20, 7.67, 1.29),
                             (-16.46, -.82, -1.64), (-16.39, -.82, 4.36)],
    "SM_Baltic_Arches_01": [(x, .64, z) for x in (-11.4, -8.15, -5.04, -1.9, 1.3)
                           for z in (-1.76, 4.75)],
    "SM_Baltic_ArchesColumns_01": [(x, .56, z) for x in (-11.30, -5.06, 1.22) for z in (-1.75, 4.69)],
}


def _pivots(frame, parts):
    for name, reference in PIVOTS.items():
        origins = np.array([Mesh(p).origin for p in parts if p["name"] == name])
        delta = _local(frame, origins)[:, None, :] - reference
        if not np.all((np.abs(delta).max(axis=2) < .08).sum(axis=0) == 1):
            return False
    return True


def _local(mesh, points):
    return (points-mesh.origin) @ np.linalg.inv(mesh.basis)


def matches(slug, parts):
    if slug != "erangel" or len(parts) != 28:
        return False
    if Counter(p["name"] for p in parts) != PARTS:
        return False
    index = {p["name"]: p for p in parts}
    frame = Mesh(index[MAIN])
    if not np.allclose(frame.basis @ frame.basis.T, np.eye(3), rtol=0, atol=.002):
        return False
    return _aligned(frame, index) and _pivots(frame, parts)


def _aligned(frame, index):
    for name in (WEST, EAST, WOOD, SPIRE):
        piece = Mesh(index[name])
        expected = (-16.37, 20.92, 1.53) if name == SPIRE else (0, 0, 0)
        if not np.allclose(piece.basis, frame.basis, rtol=0, atol=.001):
            return False
        if not np.allclose(_local(frame, piece.origin), expected, rtol=0, atol=.025):
            return False
    return np.linalg.det(frame.basis) > 0


def _outline(frame, part):
    plan = Polygon()
    inverse = np.linalg.inv(frame.basis[::2, ::2])
    for ring in part["outlines"]:
        points = (np.asarray(ring) - frame.origin[::2]) @ inverse
        plan = plan.symmetric_difference(Polygon(points).buffer(0))
    return plan


def _surface(faces):
    a, b, c = faces.transpose(1, 0, 2)
    flat = np.cross(b-a, c-a)[:, 1] > 0
    return union_all([Polygon(f[:, ::2]) for f in faces[flat]])


def _world(frame, faces):
    points = frame.world(faces).astype("<f4")
    a, b, c = points.transpose(1, 0, 2)
    return points[np.linalg.norm(np.cross(b-a, c-a), axis=1) > 1e-6]


def _attachments(group):
    fixtures = Counter(p.get("name") for p in group["fixtures"])
    loose = fixtures.pop("SM_Baltic_CeilingDamageWoodPlank_01", 0)
    broken = fixtures.pop("Baltic_Church_Floor_Broken_a1", 0)
    return (not group["doors"] and (loose, broken) in {(3, 1), (6, 0)}
            and fixtures == {PREFIX+"WallSet_02Indoor": 5, "Baltic_Cabin_Ladder_mdl": 4,
                             PREFIX+"Floor_01": 1, PREFIX+"WindowSeals_01": 1,
                             "SM_Baltic_AwningCloth_03": 1})


def _stair_opening(old, frame, top):
    stairs = _local(frame, old[f"stair_{top-7}"])
    if not np.allclose(stairs.max(axis=(0, 1)), [-12.21, 4.28, -2.28], rtol=0, atol=.02):
        return False
    base = _surface(_local(frame, old[f"slab_{top-6}"]))
    upper = _surface(_local(frame, old[f"slab_{top-5}"]))
    cut = base - upper
    return 4.8 < cut.area < 5 and (cut - box(-13.7, -6.2, -12.1, -2.2)).area < .01


def _old_assembly(old, frame):
    # Ground indexing differs between the three sites. Walk down from the cap.
    caps = [k for k in old if k.startswith("roof_")]
    if caps not in (["roof_7"], ["roof_8"]):
        return None
    top = int(caps[0][-1])
    keys = {f"{role}_{i}" for role in ("wall", "slab") for i in range(top+1)}
    if old.keys() != keys | set(caps) | {f"stair_{top-7}"}:
        return None
    cap = _local(frame, old[caps[0]])
    if abs(cap[:, :, 1].max()-31.50) > .02 or not 450 < _surface(cap).area < 453:
        return None
    if _plates(old, frame, top):
        return top
    return None


def _plates(old, frame, top):
    for depth, height, area in ((0, 28.37, 17.63), (1, 23.62, 17.63),
                                (5, 4.28, 446.77), (6, 2.22, 451.66)):
        slab = _local(frame, old[f"slab_{top-depth}"])
        if abs(slab[:, :, 1].max()-height) > .02 or abs(_surface(slab).area-area) > .6:
            return False
    return _stair_opening(old, frame, top)


def _landing(frame, slab):
    prior = _local(frame, slab)
    y = prior[:, :, 1]
    west = _surface(prior) & box(-22, -7, LANDING, 11)
    return _world(frame, prism(west, bottom=y.min(), top=y.max()))


def _spire(frame, piece):
    # The upper sections narrow substantially. They are contours of one spire.
    plan = _outline(frame, piece)
    center = _local(frame, Mesh(piece).origin)[::2]
    base = np.asarray(orient(plan.convex_hull, sign=-1).exterior.coords)[:-1, :]
    size = np.linalg.norm(base-center, axis=1).max()
    low, high = np.asarray(piece["vertical_bounds_m"]) - frame.origin[1]
    rings = [(low, size)]
    for section in piece["sections"]:
        points = np.asarray(section["segments"]).reshape(-1, 2)
        radii = np.linalg.norm(points-piece["transform"][4:], axis=1)
        rings.append((section["height_m"]-frame.origin[1], radii.max()))
    if not _valid_spire(rings, len(base), high):
        return None
    loft = []
    for height, radius in rings:
        outline = center+(base-center)*(radius/size)
        loft.append(np.insert(outline, 1, height, axis=1))
    peak = np.array([center[0], high, center[1]])
    return low, _join(loft, peak)


def _valid_spire(rings, vertices, top):
    observed = [(20.90, 2.6), (23.62, 1.37), (27.32, .46), (28.37, .11)]
    return (vertices == 6 and len(rings) == 4 and abs(top-31.48) < .02
            and np.allclose(rings, observed, rtol=0, atol=.04))


def _join(rings, peak):
    # The base runs clockwise in the east/south plane.
    faces = []
    for lower, upper in zip(rings, rings[1:]):
        for i in range(len(lower)):
            faces.append([lower[i-1], lower[i], upper[i]])
            faces.append([lower[i-1], upper[i], upper[i-1]])
    last = rings[-1]
    for i in range(len(last)):
        faces.append([last[i-1], last[i], peak])
    return np.asarray(faces)


def _limits(faces, parts):
    # Seat the wooden slopes against the higher masonry at either end.
    left, _, bottom, right, _, peak = parts[WOOD]["local_bounds_m"]
    stone = parts[MAIN]["local_bounds_m"][-1]
    eave = bottom+THICKNESS
    rise = stone-eave
    edges = [left, left+rise, right-rise, right]
    x, _, z = faces.transpose(2, 0, 1)
    low = np.interp(x, edges, [stone, eave, eave, stone])
    high = np.interp(x, edges, [stone, peak, peak, stone])
    slope = np.interp(z, [-2.12, RIDGE, 5.47], [eave, peak, eave])
    return slope, low, high


def _pitch(faces, parts, *, wall):
    # Cut before changing heights. Every fragment lies in a single roof plane.
    left, _, bottom, right, _, _ = parts[WOOD]["local_bounds_m"]
    rise = parts[MAIN]["local_bounds_m"][-1] - (bottom+THICKNESS)
    for edge in (left, left+rise, right-rise, right):
        faces = _split_eave(faces, faces[:, :, 0]-edge)
    for edge in (-2.12, RIDGE, 5.47):
        faces = _split_eave(faces, faces[:, :, 2]-edge)
    for i in (1, 2):
        limits = _limits(faces, parts)
        faces = _split_eave(faces, limits[0]-limits[i])
    top = np.clip(*_limits(faces, parts))
    y = faces[:, :, 1]
    faces[:, :, 1] = np.minimum(y, top) if wall else y+top
    return faces


def _nave(frame, parts, towers):
    # Union the original sheets before triangulation. Individual thin strips
    # would disappear at the primitive builder's minimum polygon area.
    panels = [facet for name in (WOOD, MAIN) for facet in parts[name]["roof_facets"]]
    sheet = union_all([_outline(frame, facet) for facet in panels]) - towers
    if not 191 < sheet.area < 193:
        return None
    roof = prism(sheet, bottom=-THICKNESS, top=0).astype(float)
    return _world(frame, _pitch(roof, parts, wall=False))


def _wall_height(frame, faces, parts):
    # Keep the arches and all lower geometry exact.
    below = faces[:, :, 1].max(axis=1) < frame.origin[1]+6.34
    wall = _pitch(_local(frame, faces[~below]), parts, wall=True)
    return np.concatenate([faces[below], _world(frame, wall)])


def _seat(frame, slab):
    # The original upper walls start above the nave. The placed drum begins
    # at 6.50 and the tower wall set at 7.67. Keep the centres open.
    local = _local(frame, slab)
    boundary = _surface(local)
    top = local[:, :, 1].min()
    edges = []
    for area, low in ((box(-22, -7, LANDING, 11), 7.67), (box(1, -7, 13, 11), 6.50)):
        part = boundary & area
        rim = part.buffer(.30, join_style="mitre") - part.buffer(-.20, join_style="mitre")
        edges.append(prism(rim, bottom=low, top=top))
    return _world(frame, np.concatenate(edges))


def _tower(out, frame, top, *, west, spire):
    low, pointed = spire
    for i in (top-1, top):
        del out[f"wall_{i}"], out[f"slab_{i}"]
    high = f"wall_{top-2}"
    wall = out[high].copy()
    wall[:, :, 1] = np.minimum(wall[:, :, 1], frame.origin[1]+low)
    out[high] = wall
    lid = prism(west, bottom=low-THICKNESS, top=low)
    out[f"roof_{top-2}"] = _world(frame, np.concatenate([lid, pointed]))


def build(parts, old, field, *, group):
    if not group or not _attachments(group) or not matches("erangel", parts):
        return None
    index = {p["name"]: p for p in parts}
    frame = Mesh(index[MAIN])
    top = _old_assembly(old, frame)
    if top is None:
        return None
    spire = _spire(frame, index[SPIRE])
    if spire is None:
        return None
    out = old.copy()
    del out[f"roof_{top}"]
    west = _outline(frame, index[WEST])
    towers = west | _outline(frame, index[EAST]).convex_hull
    _tower(out, frame, top, west=west, spire=spire)
    for i in (top-6, top-5):
        out[f"slab_{i}"] = _landing(frame, old[f"slab_{i}"])
    nave = _nave(frame, index, towers)
    if nave is None:
        return None
    out[f"roof_{top-5}"] = nave
    wall = f"wall_{top-5}"
    low = _wall_height(frame, old[wall], index)
    out[wall] = np.concatenate([low, _seat(frame, old[f"slab_{top-4}"])])
    return out

"""Model individual spans from their placements, independently of roof visibility."""
import re

import numpy as np

TRUSS = re.compile(r"(New|SM)_Baltic_Bridge_03_([ABC])_SZ")
BROKEN = "Baltic_BrokenBridge_01_01_SZ"
DAMAGED_DECK = "Baltic_BrokenBridge_01_Broken_03_SZ"
COLUMN = "Baltic_ABridge_A_c"
SMALL = "SM_Baltic_Bridge_01_A"
PIER = "SM_Baltic_Bridge_02_A"
RIVER = "SM_Baltic_Bridge_02_D"
WALKWAY = "SM_Baltic_Bridge_Catwalk_A_SZ"
STAIRS = {"SM_Baltic_Bridge_Stair_A", "SM_Baltic_Bridge_Stair_B_SZ",
          "SM_Baltic_Bridge_Stair_C_SZ"}
WHARF = "SM_Baltic_Wharf_WoodBridge_"
ANCHORS = {BROKEN, SMALL, RIVER}
# These fittings are represented by the integrated beams, rails, pier sets
# or damaged edge of the span. Unknown components leave the whole group alone.
FITTINGS = {
    "SM_Baltic_Bridge_01_B2", "SM_Baltic_Bridge_01_C", "SM_Baltic_Bridge_01_D",
    "SM_Baltic_Bridge_02_B", "SM_Baltic_Bridge_Stair_D_SZ",
    "Baltic_BrokenBridge_Broken_01_SZ", "Baltic_BrokenBridge_Broken_02_SZ",
} | {f"SM_Baltic_Bridge_Steel_{letter}_SZ" for letter in "ACDEFGH"}
COMPANIONS = FITTINGS | STAIRS | {WALKWAY, COLUMN, PIER, DAMAGED_DECK}
# The carrier bounds include all steelwork. Railing bases and approach road
# elevations give the running surface relative to the placement pivot.
NEW_ROAD = 3.30
OLD_ROAD = 2.75
TRUSS_HALF_WIDTH = 17.1
TOP_BEAM = 19.13
PANEL_LENGTH = 9
ROAD_DEPTH = .75
# Modern carriageways sit about 1.02 m above the column tops.
TRUSS_DEPTH = 1.10
JOINT = .08
RIVER_HALF_SPAN = 12
RIVER_HALF_WIDTH = 10.5
GAP_START = 22.3
GAP_END = 44.5


def is_span(name):
    return name in ANCHORS or TRUSS.fullmatch(name) is not None


def _bay(mesh, left, right, *, road, half, broken):
    z, y = left
    end, top = right
    for x in (-half, half):
        if broken and x < 0:
            continue
        mesh.beam((x, road, z), (x, y, z), .55)
        mesh.beam((x, y, z), (x, top, end), .70)
        mesh.beam((x, road, z), (x, top, end), .38)
        mesh.beam((x, y, z), (x, road, end), .38)
        mesh.beam((x, road+1, z), (x, road+1, end), .18)
    if not broken:
        mesh.beam((-half, y, z), (half, y, z), .48)
        mesh.beam((-half, y, z), (half, top, end), .30)
        mesh.beam((half, y, z), (-half, top, end), .30)


def _stations(start, end, damaged):
    stops = np.linspace(start, end, max(2, round((end-start)/PANEL_LENGTH)+1))
    if damaged:
        stops = sorted([v for v in stops if v < GAP_START or v > GAP_END] + [GAP_START, GAP_END])
    return stops


def _truss(part, mesh, match):
    damaged = part["name"] == BROKEN
    modern = damaged or match[1] == "New"
    road = NEW_ROAD if modern else OLD_ROAD
    _, start, _, x, end, high = part["local_bounds_m"]
    half = TRUSS_HALF_WIDTH if damaged else round(x, 1)
    start = start if not damaged and match[2] == "A" else 0.
    stops = _stations(start, end, damaged)
    levels = np.linspace(TOP_BEAM, high, len(stops))
    for i, (a, b) in enumerate(zip(stops, stops[1:])):
        _bay(mesh, (a, levels[i]), (b, levels[i+1]), road=road, half=half-.5, broken=a == GAP_START)
    # The matching broken-deck outline carries an asymmetric hole.
    if not damaged:
        depth = TRUSS_DEPTH if modern else ROAD_DEPTH
        mesh.box((-half, road-depth, start), (half, road, end), role="deck")


def _small(part, mesh):
    x, z, bottom, end, side, top = part["local_bounds_m"]
    mesh.box((x, bottom, z), (end, top, side), role="deck")
    for s in (z+.2, side-.2):
        mesh.beam((x, top+1, s), (end, top+1, s), .16)
        for station in np.linspace(x, end, 12):
            mesh.beam((station, top, s), (station, top+1, s), .15)
    for station in np.linspace(x, end, 6)[1:-1]:
        mesh.box((station-1, 0, z+1), (station+1, bottom, side-1))


def _river(part, mesh):
    # Paired D sections face opposite directions from a common centre.
    top = part["local_bounds_m"][5]
    if part["name"] == RIVER:
        mesh.box((0, top-ROAD_DEPTH, -RIVER_HALF_WIDTH),
                 (RIVER_HALF_SPAN+JOINT, top, RIVER_HALF_WIDTH), role="deck")
        for side in (-RIVER_HALF_WIDTH, RIVER_HALF_WIDTH):
            mesh.beam((0, top+1, side), (RIVER_HALF_SPAN, top+1, side), .16)
            for x in (0, 4, 8):
                mesh.beam((x, top, side), (x, top+1, side), .14)
        return
    for z in (-7, 7):
        mesh.box((-1.2, 0, z-1.2), (1.2, top-1, z+1.2))
    mesh.box((-2, top-1.8, -RIVER_HALF_WIDTH), (2, top-ROAD_DEPTH, RIVER_HALF_WIDTH))


def _walkway(part, mesh):
    x, z, low, end, side, high = part["local_bounds_m"]
    catwalk = part["name"] == WALKWAY
    top = 0 if catwalk else min(.16, high)
    mesh.box((x, top-.25, z), (end, top, side), role="deck")
    if not catwalk and low < -1:
        for s in (z+.2, side-.2):
            mesh.box((x, low, s-.1), (x+.2, top-.25, s+.1))


def _stairs(part, mesh):
    left, _, low, right, end, _ = part["local_bounds_m"]
    steps = max(1, round(-low/.2))
    for i in range(steps):
        y = low*i/steps
        mesh.box((left, y-.28, end*i/steps), (right, y, end*(i+1)/steps), role="stair")
    for x in (left, right):
        mesh.beam((x, 1, 0), (x, low+1, end), .14)
        for t in (0, .5, 1):
            mesh.beam((x, low*t, end*t), (x, low*t+1, end*t), .12)


def bridge(part, mesh):
    name = part["name"]
    match = TRUSS.fullmatch(name)
    if match or name == BROKEN:
        _truss(part, mesh, match)
    elif name == DAMAGED_DECK:
        mesh.footprint(part, TRUSS_DEPTH, top=NEW_ROAD, role="deck")
    elif name == COLUMN:
        mesh.footprint(part, part["local_bounds_m"][5], top=part["local_bounds_m"][5], role="wall")
    elif name in STAIRS:
        _stairs(part, mesh)
    elif name == SMALL:
        _small(part, mesh)
    elif name in (PIER, RIVER):
        _river(part, mesh)
    elif name == WALKWAY or name.startswith(WHARF):
        _walkway(part, mesh)
    else:
        return False
    return True

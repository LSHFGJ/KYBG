"""Miramar bridge frames reconstructed from the source placements and DSM."""
from collections import defaultdict

import numpy as np

from forms import Mesh

SPAN_LENGTH = {"Desert_Bridge_01": 67.50, "Desert_Bridge_02": 67.50,
               "Desert_Bridge_03": 33.75}
SPLICE = "Desert_Bridge_Splice"
SUPPORT = "Desert_Bridge_Support"
RAMP = "Desert_Bridge_Ramp"
RAMP_BOUNDS = (-.15, 0., -4.5, 26.37, 20.42, 2.1)
RAMP_JOINT = 1.28
SEAM_OVERLAP = .04
RAMP_PIVOTS = ((1363.05, 5887.98), (2543.46, 7181.75), (3640.11, 7133.41),
               (3650.14, 6793.59), (2571.81, 6978.65))
ROAD = 2.10  # Ramp DSM: placement height + approximately 2.1 m.
ROAD_BOTTOM = 1.35
WIDTH = 26.22
FRAME_TOP = 17.90
PANEL = 16.875
APPROACH_OVERLAP = .5
FOOTING = .5
# World road elevations inferred independently at each bridge's approach.
SITES = ((1340, 1400, 5900, 6320, 29.95),
         (3610, 3670, 6800, 7120, 3.36),
         (2530, 2590, 6990, 7150, -8.84))
# Reviewed placement origins: model suffix, basis, origin height, end overlaps.
# Each inner overlap is the larger endpoint error across the width plus 2 cm,
# rounded up to a centimetre. Unreviewed placements retain both full ends.
REVIEWED_SPANS = {
    (1366.83, 5955.50): ("02", (-.998, .056, -.056, -.998), 27.85, (.09, .5)),
    (1370.61, 6023.00): ("01", (-.998, .056, -.056, -.999), 27.85, (.14, .09)),
    (1374.39, 6090.48): ("01", (-.998, .056, -.056, -.998), 27.85, (.09, .14)),
    (1363.31, 6361.94): ("03", (.998, -.056, .056, .998), 27.85, (.04, .5)),
    (1378.16, 6157.98): ("01", (-.998, .056, -.056, -.999), 27.85, (.09, .09)),
    (1381.94, 6225.48): ("01", (-.998, .056, -.056, -.999), 27.85, (.09, .09)),
    (1385.71, 6292.98): ("01", (-.998, .056, -.056, -.999), 27.85, (.09, .09)),
    (1389.49, 6360.48): ("01", (-.998, .056, -.056, -.999), 27.85, (.04, .09)),
    (3655.00, 6895.33): ("01", (-.999, .048, -.048, -1.), 1.26, (.08, .07)),
    (3651.77, 6827.79): ("03", (-.999, .048, -.048, -1.), 1.26, (.07, .5)),
    (3661.44, 7030.46): ("01", (-.999, .048, -.048, -1.), 1.26, (.1, .11)),
    (3664.67, 7097.97): ("01", (-.999, .048, -.048, -.999), 1.26, (.04, .1)),
    (3658.22, 6962.88): ("01", (-.999, .048, -.048, -1.), 1.26, (.11, .08)),
    (3638.47, 7099.22): ("03", (.999, -.048, .048, 1.), 1.26, (.04, .5)),
    (2543.81, 7147.66): ("03", (1., .011, -.011, 1.), -10.94, (.03, .5)),
    (2570.74, 7080.34): ("01", (-1., -.011, .011, -1.), -10.94, (.13, .08)),
    (2570.03, 7147.94): ("01", (-1., -.011, .011, -1.), -10.94, (.03, .13)),
    (2571.45, 7012.80): ("03", (-1., -.011, .011, -1.), -10.94, (.08, .5)),
}


def _valid_transform(part):
    try:
        t = np.asarray(part["transform"], dtype=float)
        if t.shape != (6,) or not np.isfinite(t).all():
            return False
        matrix = t[:4].reshape(2, 2)
        return bool(np.allclose(matrix @ matrix.T, np.eye(2), atol=.015)
                    and abs(abs(np.linalg.det(matrix)) - 1) < .015)
    except (KeyError, TypeError, ValueError):
        return False


def matches(slug, parts):
    """Only replace complete bridge-only families with unscaled placements."""
    if slug != "miramar" or not parts:
        return False
    names = [p.get("name") for p in parts]
    return (any(n in SPAN_LENGTH for n in names)
            and all(n in SPAN_LENGTH or n == SPLICE for n in names)
            and all(_valid_transform(p) for p in parts))


def belongs(name):
    """The caller must restrict independent instances to Miramar."""
    return name in (SUPPORT, RAMP)


def _landing(mesh, field, start, *, end):
    # Grade to the baked terrain at the bank. The raw DSM includes the road
    # itself, while the terrain mesh can sit several metres below that surface.
    if field is None:
        raise ValueError("missing bank samples")
    stations = np.linspace(0., WIDTH, 5)
    points = mesh.world([(x, 0., end) for x in stations])
    heights = np.array([field.sample(e, s) for e, _, s in points]) - mesh.origin[1]
    if not np.isfinite(heights).all() or max(abs(heights-ROAD)) > 7.5:
        raise ValueError("approach landing outside the reviewed elevation range")
    depth = ROAD - ROAD_BOTTOM
    for i, (left, right) in enumerate(zip(stations, stations[1:])):
        mesh.panel([(left, ROAD_BOTTOM, start), (right, ROAD_BOTTOM, start),
                    (right, heights[i+1]-depth, end), (left, heights[i]-depth, end)],
                   depth, role="deck")


def _ramp(part, mesh, field):
    if not np.allclose(part["local_bounds_m"], RAMP_BOUNDS, atol=.03):
        raise ValueError("unexpected approach bounds")
    if not any(np.linalg.norm(mesh.origin[::2]-p) < .15 for p in RAMP_PIVOTS):
        raise ValueError("unreviewed approach")
    # The first 1.28 m strip is the flat joint in the projected end piece.
    # Four strips meet this edge. Overlap the joint so rounding the strips
    # independently in the overview and compact tiles cannot open a crack.
    mesh.box((0, ROAD_BOTTOM, -.1), (WIDTH, ROAD, RAMP_JOINT), role="deck")
    _landing(mesh, field, RAMP_JOINT-SEAM_OVERLAP, end=RAMP_BOUNDS[4])


def _road(part, mesh, field):
    _frame(part, mesh)
    # The southern half-span at this site has no ramp placement. The road
    # surface and bare bank meet six metres past its last truss.
    if part["name"] == "Desert_Bridge_03" and np.linalg.norm(
            mesh.origin[::2] - [1363.31, 6361.94]) < .15:
        end = SPAN_LENGTH[part["name"]]
        _landing(mesh, field, end + APPROACH_OVERLAP - SEAM_OVERLAP, end=end + 6.)


def _frame(part, mesh):
    length = SPAN_LENGTH[part["name"]]
    start, end = _deck_overlaps(part)
    mesh.box((0, ROAD_BOTTOM, -start),
             (WIDTH, ROAD, length + end), role="deck")
    steps = round(length / PANEL)
    for x in (.55, WIDTH - .55):
        mesh.beam((x, ROAD, 0), (x, ROAD, length), .35)
        mesh.beam((x, FRAME_TOP, 0), (x, FRAME_TOP, length), .45)
        for i in range(steps + 1):
            z = length * i / steps
            mesh.beam((x, ROAD, z), (x, FRAME_TOP, z), .4)
            if i < steps:
                end = length * (i + 1) / steps
                mesh.beam((x, ROAD, z), (x, FRAME_TOP, end), .25)
                mesh.beam((x, FRAME_TOP, z), (x, ROAD, end), .25)
    for i in range(steps + 1):
        z = length * i / steps
        mesh.beam((.55, FRAME_TOP, z), (WIDTH - .55, FRAME_TOP, z), .4)


def _deck_overlaps(part):
    transform = part["transform"]
    reviewed = REVIEWED_SPANS.get(tuple(transform[4:]))
    if reviewed is not None:
        suffix, basis, height, overlaps = reviewed
        if (part["name"] == "Desert_Bridge_" + suffix
                and tuple(transform[:4]) == basis
                and part["origin_height_m"] == height):
            return overlaps
    return APPROACH_OVERLAP, APPROACH_OVERLAP


def _splice(mesh):
    # The source outline contains two separated side fittings, not a cross-wall.
    for x in (.5, 25.7):
        mesh.box((x - .35, 15.59, -1.0), (x + .35, 17.55, 1.0))


def _site_road_height(east, south):
    heights = [top for x0, x1, z0, z1, top in SITES
               if x0 <= east <= x1 and z0 <= south <= z1]
    if len(heights) != 1:
        raise ValueError("support outside reviewed Miramar bridges")
    return heights[0]


def _support(part, mesh, field):
    east, south = part["transform"][4:]
    top = _site_road_height(east, south) - part["origin_height_m"] - .2
    if top <= 2:
        raise ValueError("support base is above the bridge")
    # Two piers and a cap preserve the opening visible in the plan projection.
    for x in (-18.8, -3.3):
        base = 0.
        if field is not None:
            corners = mesh.world([(x+dx, 0, z) for dx in (-1.5, 1.5) for z in (1.5, 6.4)])
            ground = min(field.sample(e, s) for e, _, s in corners)
            base = min(base, ground - mesh.origin[1] - FOOTING)
        mesh.box((x - 1.5, base, 1.5), (x + 1.5, top - 1, 6.4))
    mesh.box((-20, top - 1, .5), (0, top, 7.4))


def build(parts, *, field=None):
    layers = defaultdict(list)
    for part in parts:
        name = part["name"]
        if not _valid_transform(part):
            raise ValueError("invalid bridge transform")
        mesh = Mesh(part)
        if name in SPAN_LENGTH:
            _road(part, mesh, field)
        elif name == RAMP:
            _ramp(part, mesh, field)
        elif name == SPLICE:
            _splice(mesh)
        elif name == SUPPORT:
            _support(part, mesh, field)
        else:
            raise ValueError("unknown bridge component")
        for key in mesh.layers:
            layers[key].append(mesh.faces(key))
    if not layers:
        raise ValueError("empty bridge group")
    return {key: np.concatenate(values).astype("<f4") for key, values in layers.items()}

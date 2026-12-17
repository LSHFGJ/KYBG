"""Open warehouse shells using the footprint, door cuts and roof pitch."""
from dataclasses import dataclass

import numpy as np

SMALL = "SM_Baltic_HS_WareHouse_01"
LARGE = "Erangel_Large_Warehouse"
WALL = .28
ROOF = .2
FRAME = .18
TRACE_BAND = .45
MIN_OPENING = 2.


@dataclass(frozen=True)
class Hall:
    # Cross-sections are expressed relative to the source pivot, in metres.
    floor: float
    eave: float
    half_door: float
    head: float
    inset: float
    half_depth: float
    bays: int


# The sheet placements on the short sheds run from roughly 6.5 to 11 m.
# The taller halls have door cuts up to 7.1 m and roof frames near 13 m.
HALLS = {
    SMALL: Hall(.4, 6.45, 4.2, 4.85, .4, 9.75, 5),
    LARGE: Hall(.05, 12.15, 6.1, 7.1, 1.1, 12.25, 7),
}


def _ends(mesh, ends, spec, *, peak):
    z = spec.half_depth
    for x in ends:
        for a, b in [(-z, -spec.half_door), (spec.half_door, z)]:
            mesh.box((x-WALL/2, spec.floor, a), (x+WALL/2, spec.eave, b))
        mesh.box((x-WALL/2, spec.head, -spec.half_door), (x+WALL/2, spec.eave, spec.half_door))
        mesh.triangle([(x, spec.eave, -z), (x, peak, 0), (x, spec.eave, z)])
        for side in (-spec.half_door, spec.half_door):
            mesh.beam((x, spec.floor, side), (x, spec.head, side), WALL+.1)


def _trace(part, mesh):
    if not part.get("sections"):
        return np.empty((0, 2, 2))
    # Return to the model frame before measuring gaps in the lowest wall cut.
    lines = np.asarray(part["sections"][0]["segments"]).reshape(-1, 2, 2)
    axes = [0, 2]
    return (lines - mesh.origin[axes]) @ np.linalg.inv(mesh.basis[axes][:, axes])


def _openings(lines, side):
    near = np.max(np.abs(lines[:, :, 1] - side), axis=1) < TRACE_BAND
    spans = sorted(map(tuple, np.sort(lines[near, :, 0], axis=1)))
    if not spans:
        return []
    gaps, end = [], spans[0][1]
    for start, stop in spans[1:]:
        if start - end >= MIN_OPENING:
            gaps.append((end, start))
        end = max(end, stop)
    return gaps


def _walls(mesh, ends, spec, *, peak, lines):
    left, right = ends
    z = spec.half_depth
    for s in (-z, z):
        gaps = _openings(lines, s)
        mesh.box((left, spec.head, s-WALL/2), (right, spec.eave, s+WALL/2))
        start = left
        for a, b in [*gaps, (right, right)]:
            if a > start:
                mesh.box((start, spec.floor, s-WALL/2), (a, spec.head, s+WALL/2))
            start = b
        for i in range(1, spec.bays):
            x = left + (right-left)*i/spec.bays
            base = spec.head if any(a < x < b for a, b in gaps) else spec.floor
            mesh.beam((x, base, s), (x, spec.eave, s), WALL+.14)
            mesh.beam((x, spec.eave-ROOF-FRAME, s), (x, peak-FRAME, 0), FRAME)


def rebuild_hall(part, mesh):
    spec = HALLS[part["name"]]
    left, _, _, right, south, peak = part["local_bounds_m"]
    ends = left + spec.inset, right - spec.inset
    z = spec.half_depth
    mesh.box((ends[0], spec.floor-1., -z), (ends[1], spec.floor, z), role="slab")
    _walls(mesh, ends, spec, peak=peak-ROOF, lines=_trace(part, mesh))
    _ends(mesh, ends, spec, peak=peak-ROOF)
    for s in (-south, south):
        eave = peak - (peak-spec.eave) * south / z
        mesh.panel([(left, eave-ROOF, s), (right, eave-ROOF, s),
                    (right, peak-ROOF, 0), (left, peak-ROOF, 0)], ROOF)
    mesh.beam((left, peak-.1, 0), (right, peak-.1, 0), ROOF, role="roof")

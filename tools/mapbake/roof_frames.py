"""Open supports for the verified Sanhok roofs that lack building shells."""
from collections import namedtuple
from functools import lru_cache

import numpy as np
from tiled_pipeline.resources import TILE

from forms import Mesh
from mesh_io import read_mesh
from survey import EMPTY, heights

MODULE = "SM_DES_Rural_Small_01_Roof_Module_03"
BEAM = "HM_DES_HS_Small_03_Beam_01"
PILLAR = "SM_DES_Rural_WallPillar_01"
TYPES = {"bungalow", "bungalow_wing", "thatch", "cottage"}
Frame = namedtuple("Frame", "center half axes roof low")
# Panel thickness is 6-12 cm. Seat posts inside the panel, below its top skin.
SEATING = .045
FOOTING = .07
HALF_POST = .105
HEADER_DROP = .32


def layout(parts, roof, kind):
    module = next(p for p in parts if p["name"] == MODULE)
    normal = np.asarray(module["transform"][:2], dtype=float)
    normal = normal / np.linalg.norm(normal)
    axes = np.array([normal, [-normal[1], normal[0]]])
    if kind == "bungalow":
        # Use only the two large slopes, never the narrow beam triangles.
        a, b, c = roof.transpose(1, 0, 2)
        roof = roof[abs(np.cross(b-a, c-a)[:, 1]) > 10]
    points = roof.reshape(-1, 3)
    uv = points[:, ::2] @ axes.T
    center = (uv.max(0) + uv.min(0)) * .5 @ axes
    low = points[:, 1].min()
    if kind == "bungalow_wing":
        # Match the pillars at the first sheet row, inside the overhang.
        low = min(p["origin_height_m"] for p in parts if p["name"] == MODULE) - .06
    return Frame(center, np.ptp(uv, axis=0) / 2, axes, roof, low)


def _collect(snapshot):
    posts = {BEAM: [], PILLAR: []}
    for job in snapshot.jobs.values():
        for _, row in job.get("instances", ()):
            name = snapshot.models[row[0]]["name"]
            if name not in posts:
                continue
            a, b, c, d = row[1:5]
            # Some beam placements are rotated onto their side.
            if .2 < abs(a*d - b*c) < 2:
                posts[name].append(row[5:8])
    return {name: np.asarray(rows, dtype=float).reshape(-1, 3) for name, rows in posts.items()}


def _anchors(placements, frame, side):
    uv = (placements[:, :2] - frame.center) @ frame.axes.T
    offset = frame.low - placements[:, 2]
    usable = ((offset > 3) & (offset < 4.2) & (np.abs(uv[:, 0]-side) < .16)
              & (np.abs(uv[:, 1]) < frame.half[1]-.3))
    return uv[usable][np.argsort(uv[usable, 1])]


def _sides(frame, kind):
    width = frame.half[0]
    if kind == "bungalow":
        return (-5.05, 5.05)
    if kind == "bungalow_wing":
        return (width - 5.82,)  # Measured from the ridge.
    if kind == "cottage":
        # Each cottage group owns a single slope or its narrow eave extension.
        return (-width + min(.95, width * .43),)
    return (.72 * width, -.72 * width)


def _line(frame, kind, side, *, anchors):
    length = frame.half[1]
    if kind == "bungalow":
        surveyed = _anchors(anchors[BEAM], frame, side)
        if len(surveyed) == 5:
            # The measured end frames lie beyond the five interior uprights.
            return np.vstack(([side, -11.1], surveyed, [side, 11.1]))
    if kind == "bungalow_wing":
        surveyed = _anchors(anchors[PILLAR], frame, side)
        if len(surveyed) == 7:
            return surveyed
    # Missing post coordinates. Keep the centre open and support the eave
    # inside the measured sheet perimeter. Do not infer walls or storeys.
    count = 7 if length > 10 else 2
    reach = length - (1.7 if count == 7 else .95)
    return np.column_stack((np.full(count, side), np.linspace(-reach, reach, count)))


def _clearance(mesh, points):
    inside = np.zeros(len(points), dtype=bool)
    for name, faces in mesh.items():
        if not name.startswith(("stair_", "balcony_")):
            continue
        flat = faces[:, :, ::2]
        a, b = flat.min(1) - .25, flat.max(1) + .25
        hit = (points[:, None] >= a) & (points[:, None] <= b)
        inside |= hit.all(2).any(1)
    return inside


def _uprights(mesh, uv, roof, *, base, top):
    # Rake all four corners against the actual roof. A flat cap, even just a
    # few centimetres under the centre, can protrude through the low side.
    offsets = HALF_POST * np.array([[-1, -1], [1, -1], [1, 1], [-1, 1]])
    corners = (uv[:, None, :] + offsets).reshape(-1, 2)
    lower = mesh.world(np.column_stack((corners[:, 0], np.repeat(base-FOOTING, 4), corners[:, 1])))
    upper = lower.copy()
    raw = heights(roof, upper[:, ::2])
    raw[~np.isfinite(raw)] = (np.repeat(top, 4) - HALF_POST)[~np.isfinite(raw)]
    upper[:, 1] = raw - SEATING
    for foot, cap in zip(lower.reshape(-1, 4, 3), upper.reshape(-1, 4, 3)):
        mesh._solid(np.vstack((foot, cap)), "wall")


def _frame_line(mesh, uv, profile, *, roof):
    base, top, blocked = profile
    # Keep a clear corridor and leave existing landings untouched.
    valid = np.isfinite(top) & np.isfinite(base) & (top-base > .45) & (top-base < 11)
    keep = valid & ~blocked
    if not keep.any():
        return
    uv = uv[keep]
    _uprights(mesh, uv, roof, base=base[keep], top=top[keep])
    posts = np.column_stack((uv[:, 0], top[keep]-HEADER_DROP, uv[:, 1]))
    for a, b in zip(posts, posts[1:]):
        if 1. < b[2]-a[2] < 9.5 and abs(a[1]-b[1]) < .4:
            mesh.beam(a, b, .19)


class FrameIndex:
    """Look up independent uprights and sample the terrain in its owning cell."""

    def __init__(self, snapshot):
        self.snapshot = snapshot
        self.anchors = _collect(snapshot)

    @lru_cache(maxsize=8)
    def _cell(self, key):
        layers = read_mesh(self.snapshot.detail(key))
        return {k: v for k, v in layers.items()
                if k == "Ground" or k.startswith(("stair_", "balcony_"))}

    def ground(self, points):
        base = np.full(len(points), -np.inf)
        blocked = np.zeros(len(points), dtype=bool)
        indices = np.floor((points-self.snapshot.field.origin)/TILE).astype(int)
        for x, z in np.unique(indices, axis=0):
            key = f"{x}_{z}"
            if key not in self.snapshot.tiles:
                continue
            focus = (indices == [x, z]).all(1)
            mesh = self._cell(key)
            faces = mesh["Ground"]
            selected = points[focus]
            xz = faces[:, :, ::2]
            hit = (xz.min(1) <= selected.max(0)) & (xz.max(1) >= selected.min(0))
            base[focus] = heights(faces[hit.all(1)], selected)
            blocked[focus] = _clearance(mesh, selected)
        return base, blocked

    def attach(self, kind, parts, layers):
        if kind not in TYPES:
            return layers
        frame = layout(parts, layers["roof_0"], kind)
        mesh = Mesh(dict(transform=[*frame.axes.ravel(), *frame.center], origin_height_m=0))
        for side in _sides(frame, kind):
            uv = _line(frame, kind, side, anchors=self.anchors)
            positions = frame.center + uv @ frame.axes
            top = heights(frame.roof, positions)
            base, blocked = self.ground(positions)
            _frame_line(mesh, uv, (base, top, blocked), roof=frame.roof)
        supports = mesh.faces("wall_0")
        if not len(supports):
            return None
        wall = np.concatenate([layers.get("wall_0", EMPTY), supports])
        return {**layers, "wall_0": wall}

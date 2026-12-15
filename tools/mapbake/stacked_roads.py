"""Return the Taego transverse road to the level of its two adjoining tiles."""
from dataclasses import dataclass

import numpy as np
from shapely.geometry import Polygon, LineString

from deck_joints import footprint
from mesh_io import read_mesh
from minor_crossings import WEST_ROAD_HEIGHT

OWNER = "5_15"
BRIDGE = "6_14"
NEIGHBOURS = ("5_14", "6_15")
UPPER = 28.8
# End edges of the spline whose height samples landed on the viaduct.
JOINTS = (((1534.29, 3834.74), (1516.77, 3850.63)),
          ((1536.21, 3873.02), (1554.4, 3857.89)))


@dataclass
class Crossing:
    original: np.ndarray
    lowered: np.ndarray

    def sources(self, key, current):
        """Let the connecting bridge end its rails and ramps at this road."""
        if key != BRIDGE:
            return current
        decks = [current["deck_0"], self.lowered]
        return {**current, "deck_0": np.concatenate(decks)}

    def relocate(self, edits, report):
        _, reports, changes, horizons = edits
        changes["deck_0"].append(self.lowered)
        layers = {"deck_0": self.lowered}
        horizons.append((None, layers))
        parts = [dict(name="Transverse road", key=OWNER+"/deck/0")]
        reports.append(report("lower_road", parts, {"deck_0": self.original}, fresh=layers))
        return []


def _connected(views, plan):
    upper = footprint(views.get(OWNER), UPPER)
    if plan.difference(upper).area > .05:
        return False
    for key, ends in zip(NEIGHBOURS, JOINTS):
        side = footprint(views.get(key), WEST_ROAD_HEIGHT)
        edge = LineString(ends)
        if not plan.boundary.buffer(.005).covers(edge) or not side.buffer(.005).covers(edge):
            return False
    return True


def match(rings, detail, overview):
    if len(rings) != 1:
        return None
    plan = Polygon(rings[0])
    if not plan.is_valid or abs(plan.area-713.45) > .1:
        return None
    if not all(_connected(views, plan) for views in (detail, overview)):
        return None
    faces = detail[OWNER]
    if abs(faces[:, :, 1].min() - (UPPER-.38)) > .01 or abs(faces[:, :, 1].max()-UPPER) > .01:
        return None
    moved = faces.copy()
    moved[:, :, 1] -= UPPER-WEST_ROAD_HEIGHT
    return Crossing(faces, moved)


def prepare(snapshot, piers, overview):
    if snapshot.slug != "taego" or not {OWNER, BRIDGE}.issubset(piers):
        return None
    rings = snapshot.jobs[OWNER].get("decks", [])
    owners = (OWNER, *NEIGHBOURS)
    detail = {k: read_mesh(snapshot.detail(k)).get("deck_0") for k in owners}
    far = {k: overview.get("City_"+k) for k in owners}
    return match(rings, detail, far)


def confirm(crossing, changes):
    if not crossing:
        return
    west = {item["kind"] for item in changes.get(BRIDGE, ())}
    road = {item["kind"] for item in changes.get(OWNER, ())}
    if not {"minor_span", "long_span"} <= west or "lower_road" not in road:
        raise ValueError("the transverse road requires both levels of the Taego bridge")

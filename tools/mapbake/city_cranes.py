"""Replace isolated Deston crane groups with open structural frames."""
from collections import Counter, defaultdict
import math

import numpy as np
from cranes import crane
from forms import Mesh

NAMES = {"SM_Crane_Tower", "SM_Crane_Arm", "SM_Crane_Lift", "SM_Crane_Base"}


def _rigid(values):
    if len(values) != 6 or not all(math.isfinite(x) for x in values):
        return False
    a, b, c, d = values[:4]
    return (abs(math.hypot(a, b)-1) < .03 and
            abs(math.hypot(c, d)-1) < .03 and abs(a*c+b*d) < .03)


def _distance(a, b):
    return math.hypot(a[4]-b[4], a[5]-b[5])


def matches(slug, parts):
    if slug != "deston" or Counter(p.get("name") for p in parts) != Counter(NAMES):
        return False
    if not all(_rigid(p.get("transform", ())) for p in parts):
        return False
    transforms = {p["name"]: p["transform"] for p in parts}
    tower = transforms["SM_Crane_Tower"]
    return (_distance(tower, transforms["SM_Crane_Base"]) < .5 and
            _distance(tower, transforms["SM_Crane_Arm"]) < 2 and
            _distance(tower, transforms["SM_Crane_Lift"]) < 55)


def build(parts, old):
    """Return complete replacement layers; old belongs to this pure group only."""
    del old
    layers = defaultdict(list)
    for part in parts:
        mesh = Mesh(part)
        if not crane(part, mesh):
            raise ValueError("unexpected crane component")
        for name in mesh.layers:
            layers[name].append(mesh.faces(name))
    if not layers:
        raise ValueError("empty crane group")
    return {name: np.concatenate(faces).astype("<f4") for name, faces in layers.items()}

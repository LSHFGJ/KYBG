"""Find overlapping geometry by its real extent, regardless of the owning cell."""
from collections import defaultdict

import numpy as np

from mesh_io import load, read_mesh


# Account for supported eave and deck extensions beyond the placement bounds.
BORDER_M = 1.


def placement_extent(parts):
    corners = []
    for part in parts:
        a, b, c, d, east, south = part["transform"]
        x0, z0, _, x1, z1, _ = part["local_bounds_m"]
        corners.extend((a*x+c*z+east, b*x+d*z+south)
                       for x in (x0, x1) for z in (z0, z1))
    xy = np.asarray(corners)
    return xy.min(axis=0)-BORDER_M, xy.max(axis=0)+BORDER_M


def _extent(blob):
    doc, _ = load(blob)
    attrs = [doc["accessors"][p["attributes"]["POSITION"]]
             for node in doc["nodes"] if "mesh" in node and node["name"] != "Ground"
             for p in doc["meshes"][node["mesh"]]["primitives"]]
    if not attrs:
        return np.full(2, np.inf), np.full(2, -np.inf)
    low = np.min([a["min"][::2] for a in attrs], axis=0)
    high = np.max([a["max"][::2] for a in attrs], axis=0)
    return low, high


def _crop(layers, low, high):
    for name, faces in layers.items():
        if name == "Ground":
            continue
        points = faces[:, :, ::2]
        near = np.all((points.max(1) >= low) & (points.min(1) <= high), axis=1)
        if near.any():
            yield name, faces[near]


class Neighbours:
    def __init__(self, snapshot, revised):
        self.snapshot = snapshot
        self.tiles = revised / "tiles"
        self.keys = list(snapshot.tiles)
        self.indices = {key: i for i, key in enumerate(self.keys)}
        bounds = np.asarray([_extent(self.blob(key)) for key in self.keys])
        self.low, self.high = bounds[:, 0], bounds[:, 1]

    def blob(self, key):
        path = self.tiles / (key + ".glb")
        return path.read_bytes() if path.is_file() else self.snapshot.detail(key)

    def include(self, key, additions):
        # Later owners must also see placements added during this pass.
        i = self.indices[key]
        for faces in additions:
            points = faces[:, :, ::2].reshape(-1, 2)
            self.low[i] = np.minimum(self.low[i], points.min(0))
            self.high[i] = np.maximum(self.high[i], points.max(0))

    def around(self, owner, parts):
        low, high = placement_extent(parts)
        matches = np.all((self.high >= low) & (self.low <= high), axis=1)
        matches[self.indices[owner]] = False
        chunks = defaultdict(list)
        for i in np.flatnonzero(matches):
            other = read_mesh(self.blob(self.keys[i]))
            for name, faces in _crop(other, low, high):
                chunks[name].append(faces)
        return {name: np.concatenate(values) for name, values in chunks.items()}

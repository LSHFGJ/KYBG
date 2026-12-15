"""Rasterise published surfaces on the source height grid, across tile boundaries."""
import numpy as np


# Heights are in world metres. Area tests use grid cells, independent of map size.
PARALLEL = 1e-9
EDGE = 1e-7
BATCH_PIXELS = 131072
STRUCTURES = {"roof", "deck", "slab", "balcony", "wall", "stair"}
LEVEL_VARIATION_M = .05
MAX_FOOTING_M = 1.1


def _corners(faces, sides):
    """Find exact vertical joins between the two skins of a deep footing."""
    joins = {}
    for triangle in faces[sides]:
        for a, b in ((0, 1), (1, 2), (2, 0)):
            x, y, z = triangle[a]
            u, h, v = triangle[b]
            if x == u and z == v and y != h:
                joins[(x, min(y, h), z)] = (x, max(y, h), z)
    return joins


def _slab_surfaces(faces):
    depth = np.ptp(faces[:, :, 1], axis=1)
    level = depth < LEVEL_VARIATION_M
    # The height histogram already merges the two faces of shallow plates.
    sides = (depth > .45) & (depth <= MAX_FOOTING_M)
    if not sides.any():
        return level
    joins = _corners(faces, sides)
    a, b, c = faces.transpose(1, 0, 2)
    normal = np.cross(b-a, c-a)[:, 1]
    tops = {tuple(p) for p in faces[level & (normal > 0)].reshape(-1, 3)}
    for i in np.flatnonzero(level & (normal < 0)):
        ends = [joins.get(tuple(p)) for p in faces[i]]
        if all(end in tops for end in ends) and len({end[1] for end in ends}) == 1:
            level[i] = False
    return level


def _ranges(count):
    """Bound the temporary point arrays even for a map-wide triangle."""
    ends = count.cumsum()
    start = np.r_[0, ends[:-1]]
    for low in range(0, int(ends[-1]), BATCH_PIXELS):
        high = min(low + BATCH_PIXELS, ends[-1])
        first, last = np.searchsorted(ends, [low, high-1], side="right")
        spans = np.arange(first, last+1)
        sizes = np.minimum(ends[spans], high) - np.maximum(start[spans], low)
        face = np.repeat(spans, sizes)
        yield face, np.arange(low, high) - start[face]


def _sample(xz, y, shape):
    """Yield finite projected intersections. Either winding can be visible."""
    a, b, c = xz.transpose(1, 0, 2)
    u, v = b-a, c-a
    det = u[:, 0]*v[:, 1] - v[:, 0]*u[:, 1]
    lo = np.maximum(0, np.ceil(xz.min(axis=1)-EDGE))
    hi = np.minimum(np.subtract(shape[::-1], 1), np.floor(xz.max(axis=1)+EDGE))
    keep = (hi >= lo).all(axis=1) & (abs(det) > PARALLEL)
    if not np.any(keep):
        return
    first = np.flatnonzero(keep)
    size = (hi[keep]-lo[keep]+1).astype(np.int64)
    start = lo[keep].astype(np.int64)
    for bins, offset in _ranges(size[:, 0]*size[:, 1]):
        tri = first[bins]
        col = start[bins, 0] + offset % size[bins, 0]
        row = start[bins, 1] + offset // size[bins, 0]
        dx, dz = col-a[tri, 0], row-a[tri, 1]
        s = (dx*v[tri, 1] - dz*v[tri, 0]) / det[tri]
        t = (dz*u[tri, 0] - dx*u[tri, 1]) / det[tri]
        hit = (s >= -EDGE) & (t >= -EDGE) & (s+t <= 1+EDGE)
        h = y[tri, 0]*(1-s-t) + y[tri, 1]*s + y[tri, 2]*t
        yield (row[hit], col[hit]), h[hit]


class SurfaceIndex:
    """Sparse index over all tile owners, preserving negative and stacked heights."""
    def __init__(self, shape, batches):
        self.shape = shape
        if not batches:
            self.cells = np.empty(0, dtype=np.int64)
            self.heights = np.empty(0)
            return
        cells, heights = (np.concatenate(chunks) for chunks in zip(*batches))
        order = cells.argsort()
        self.cells = cells[order]
        self.heights = heights[order]

    def query(self, points):
        pixels = np.ravel_multi_index(points, self.shape)
        first = np.searchsorted(self.cells, pixels)
        counts = np.searchsorted(self.cells, pixels, side="right") - first
        starts = np.cumsum(counts) - counts
        indices = np.repeat(first - starts, counts) + np.arange(counts.sum())
        return self.cells[indices], self.heights[indices]


class SurfaceScan:
    def __init__(self, field):
        self.origin = np.asarray(field.origin, dtype=float) + field.step/2
        self.step = field.step
        self.top = np.full(field.surface.shape, -np.inf, dtype="<f4")
        self.decks = []
        self.roofs = np.full_like(self.top, -np.inf)
        self.slabs = []

    def add(self, layers):
        for name, faces in layers.items():
            role = name.split("_", 1)[0]
            if role not in STRUCTURES or not len(faces):
                continue
            xz = (faces[:, :, ::2] - self.origin)/self.step
            if role == "slab":
                level = _slab_surfaces(faces)
                for where, values in _sample(xz[level], faces[level, :, 1], self.top.shape):
                    cells = np.ravel_multi_index(where, self.top.shape)
                    self.slabs.append((cells, values.astype("<f4")))
            for where, values in _sample(xz, faces[:, :, 1], self.top.shape):
                np.maximum.at(self.top, where, values)
                if role == "roof":
                    np.maximum.at(self.roofs, where, values)
                if role == "deck":
                    cells = np.ravel_multi_index(where, self.top.shape)
                    self.decks.append((cells, values.astype("<f4")))

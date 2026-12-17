"""Conform only the surveyed terminal panels to their landing banks."""
import numpy as np

from landings import _local_heights, approach_terrain
from mesh_io import read_mesh

# The western landing is one panel. The eastern pair crosses a tile boundary.
# Reserve extra clearance for the convex bank between the eastern corners.
LANDINGS = (
    ((("3_19", 4),), .08),
    ((("27_19", 22), ("27_20", 1)), .18),
)
MAX_RISE_PER_METRE = .12


def _fit(faces, grounds, clearance):
    # Interpolate the smallest rise that clears each bank corner and tapers
    # toward the horizontal planks. Share the same fit across both tile owners.
    points, index = np.unique(faces.reshape(-1, 3)[:, ::2], axis=0, return_inverse=True)
    bank = np.maximum.reduce([_local_heights(mesh, points) for mesh in grounds])
    if not np.isfinite(bank).all():
        return faces
    top = faces[:, :, 1].max()
    distance = np.linalg.norm(points[:, None] - points, axis=-1)
    needed = bank + clearance - top
    lift = np.maximum(0., (needed - distance * MAX_RISE_PER_METRE).max(axis=1))
    if lift.max() > 1.2:
        raise ValueError("unsurveyed boardwalk bank height")
    graded = faces.copy()
    graded[:, :, 1] += lift[index].reshape(faces.shape[:2])
    return graded


def _landing_available(groups, run):
    return all(i in groups.get(key, {}) for key, i in run)


def _split_panels(graded, panels):
    lengths = np.cumsum([len(mesh) for mesh in panels])
    return np.split(graded, lengths[:-1])


def connect(groups, detail, *, overview, updates):
    for run, clearance in LANDINGS:
        if not _landing_available(groups, run):
            continue
        ground = {key: read_mesh(detail(key)).get("Ground") for key, _ in run}
        if any(mesh is None for mesh in ground.values()):
            continue
        panels = [groups[key][i] for key, i in run]
        graded = _fit(np.concatenate(panels), ground.values(), clearance)
        for (key, i), mesh in zip(run, _split_panels(graded, panels), strict=True):
            groups[key][i] = mesh
            low = "Low_" + key
            if low in overview and approach_terrain(ground[key], overview[low], graded) is not None:
                updates[low] = ground[key]

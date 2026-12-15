"""Approximate surveyed cable stays using both sets of placed anchors."""
from collections import Counter, defaultdict

import numpy as np
from engine.normalize import instance_record

from forms import Mesh
from survey import heights


CABLE = "SM_NE_L_CSBridge_Cable"
TOWER = CABLE + "Tower"
LOWER = CABLE + "A"
UPPER = CABLE + "B"
EXPECTED = {TOWER: 1, LOWER: 40, UPPER: 40, CABLE: 4}
BOUNDS = [-2.29, -26.41, -36.81, 2.29, 26.41, 53.44]
LEVEL = .12
POST_WIDTH = 3.5
BEARING_DEPTH = 1.8
CABLE_WIDTH = .24


def _local(mesh, parts):
    points = np.array([Mesh(p).origin for p in parts])
    return (points - mesh.origin) @ np.linalg.inv(mesh.basis)


def _placements(snapshot):
    items = {}
    for key, job in snapshot.jobs.items():
        grouped = {u for group in job.get("families", ()) for u in group}
        for uid, row in job.get("instances", ()):
            model = snapshot.models[row[0]]
            if model["name"] in EXPECTED and uid not in grouped:
                items[uid] = key, instance_record(row, model, key=uid)
    return items


def collect(snapshot):
    # An owner can contain bridge parts from several neighbouring cells.
    # Match the four anchor fans in world space, not by source tile prefix.
    if snapshot.slug != "rondo":
        return
    items = _placements(snapshot)
    anchors = [p for _, p in items.values() if p["name"] != TOWER]
    for key, tower in items.values():
        if tower["name"] != TOWER or not anchors:
            continue
        mesh = Mesh(tower)
        if not np.allclose(mesh.basis @ mesh.basis.T, np.eye(3), atol=.004):
            continue
        local = _local(mesh, anchors)
        near = (abs(local[:, 0]) < 78) & (abs(local[:, 2]) < 14)
        group = [tower, *(anchors[i] for i in np.flatnonzero(near))]
        if Counter(p["name"] for p in group) == EXPECTED:
            yield key, group


def _fans(mesh, parts):
    if Counter(p["name"] for p in parts) != EXPECTED:
        return []
    local = _local(mesh, parts)
    by_side = defaultdict(lambda: defaultdict(list))
    for part, (x, y, z) in zip(parts[1:], local[1:]):
        by_side[x > 0, z > 0][part["name"]].append((x, y, z))
    if len(by_side) != 4:
        return []
    return [_pairs(group) for group in by_side.values()]


def _pairs(group):
    if (len(group[CABLE]), len(group[LOWER]), len(group[UPPER])) != (1, 10, 10):
        return []
    lower = np.array(sorted(group[LOWER], key=lambda p: abs(p[0])))
    upper = np.array(sorted(group[UPPER], key=lambda p: p[1]))
    # Outer deck anchors run to the uppermost sockets. Require the whole
    # sequence so a missing item cannot shift the pairing on one side.
    lo = np.array([np.arange(3, 13)*6.4, [-1.38]*10, [13.3]*10]).T
    hi = np.array([[1.6]*10, 25.87+np.arange(10)*1.97, 6.2-np.arange(10)*.08]).T
    if not np.allclose(np.abs(lower), abs(lo), atol=.2) or not np.allclose(np.abs(upper), hi, atol=.2):
        return []
    if np.linalg.norm(lower[-1]-group[CABLE][0]) > .2:
        return []
    if lower[:, 1].max() > -1. or upper[:, 1].min() < 25.:
        return []
    return list(zip(lower, upper))


def _has_road(mesh, layers):
    # Avoid free-standing towers when a mixed family was not rebuilt.
    points = mesh.world([(x, 0., z) for x in np.linspace(-76.8, 76.8, 155)
                         for z in (-11., 0., 11.)])[:, ::2]
    deck = layers.get("deck_0")
    if deck is None:
        return False
    level = mesh.origin[1] + LEVEL
    plan = deck[:, :, ::2]
    near = np.all((plan.max(1) >= points.min(0)) & (plan.min(1) <= points.max(0)), axis=1)
    values = heights(deck[near], points)
    return np.all(np.abs(values - level) < .3)


def _has_tower(mesh, layers):
    faces = layers.get("wall_0")
    if faces is None:
        return False
    high = faces[faces[:, :, 1].min(axis=1) > mesh.origin[1]+20]
    local = (high.reshape(-1, 3)-mesh.origin) @ np.linalg.inv(mesh.basis)
    return np.any((abs(local[:, 0]) < 3.) & (abs(local[:, 2]) < 16.))


def _pylon(mesh, field, sign):
    # Outside the road envelope below the angled upper chords.
    base = sign*18.
    toe = mesh.world([(x, 0., base+z) for x in (-2., 0., 2.) for z in (-3., 0., 3.)])
    terrain = np.array([field.sample(e, s) for e, _, s in toe]) - mesh.origin[1]
    if not np.isfinite(terrain).all() or terrain.min() < -40. or terrain.max() > -3.:
        return False
    y = min(BOUNDS[2], terrain.min()-.25)
    mesh.box((-2.29, y, base-6.3), (2.29, -BEARING_DEPTH, base+6.3))
    # Each chord follows the socket line above the clear roadway.
    joint = (0., 25.87, sign*6.2)
    mesh.beam((0., -2., base), joint, POST_WIDTH)
    mesh.beam(joint, (0., 51.5, sign*5.1), POST_WIDTH)
    return True


def _add_stays(mesh, pairs):
    for lower, upper in pairs:
        x, _, z = lower
        start = (x, -.50, z)
        mesh.box((x-.32, -1.4, z-.25), (x+.32, .09, z+.25))
        mesh.beam(start, upper, CABLE_WIDTH)


def _matches(parts):
    if not parts or parts[0]["name"] != TOWER:
        return False
    return np.allclose(parts[0]["local_bounds_m"], BOUNDS, atol=.03, rtol=0)


def _supported(mesh, layers, field):
    peak = field.sample(*mesh.origin[::2], raw=True)
    if not np.isfinite(peak) or abs(peak-mesh.origin[1]-BOUNDS[-1]) > .5:
        return False
    return _has_road(mesh, layers) and not _has_tower(mesh, layers)


def restore(parts, layers, field):
    if not _matches(parts):
        return None
    mesh = Mesh(parts[0])
    fans = _fans(mesh, parts)
    if not fans or not all(fans) or not _supported(mesh, layers, field):
        return None
    if not all(_pylon(mesh, field, side) for side in (-1, 1)):
        return None
    mesh.box((-2., -BEARING_DEPTH, -19.), (2., -.62, 19.))
    mesh.box((-1.8, 50., -6.8), (1.8, BOUNDS[-1], 6.8))
    for pairs in fans:
        _add_stays(mesh, pairs)
    return {"wall_0": mesh.faces("wall_0")}

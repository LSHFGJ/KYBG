"""Restore connected road panels whose source heights sampled a gap or a neighbouring object."""
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache

import numpy as np
from shapely import contains_xy
from shapely.geometry import Polygon
from tiled_pipeline import massing

import bay_grade
import delta_grades
from deck_joints import footprint
from forms import prism
from mesh_io import read_mesh
from road_steps import segments


@dataclass(frozen=True)
class Panel:
    key: str
    index: int
    old: float | None
    # Only the panels to be changed have a surveyed centre and area.
    site: tuple[float, float, float] | None = None
    fit: Callable | None = None


def gap(key, i, dimensions):
    return Panel(key, i, None, site=dimensions)


# Traversal order matters. The unchanged panels anchor the level at an actual
# common edge in both meshes. Each changed panel must still have its old shape.
RUNS = {
    "deston": [
        (5., [Panel("26_16", 3, None, site=(6829.05, 4304.64, 522.86), fit=delta_grades.wall_approach),
              Panel("26_16", 5, 21.2)]),
        (17.5, [Panel("21_13", 0, 17.5),
                Panel("21_13", 4, 22.2955, site=(5594.29, 3380.56, 56.22), fit=delta_grades.tunnel)]),
        (24.35, [Panel("12_14", 6, 24.35),
                 Panel("12_15", 0, 32.1, site=(3117.49, 3852.97, 768.67), fit=delta_grades.coast)]),
        (5.1, [gap("24_17", 2, (6194.76, 4422.59, 200.6)),
               Panel("24_17", 4, 9.7795, site=(6194.67, 4406.71, 50.17), fit=delta_grades.station)]),
        (13.345, [Panel("21_21", 0, 13.345), gap("21_20", 1, (5402.68, 5374.08, 56.8))]),
        (32.348, [Panel("20_11", 0, 32.348), gap("19_11", 2, (5118.52, 2829.18, 49.6))]),
        (2.5, [Panel("22_17", 0, 2.5), gap("22_16", 1, (5642.79, 4337.68, 300.))]),
        (5., [Panel("25_16", 0, 5.),
              Panel("25_17", 0, 3.3, site=(6483.14, 4365.69, 535.4), fit=delta_grades.slipway)]),
        (15.4, [Panel("25_7", 3, 15.4),
                Panel("25_7", 1, 19.425, site=(6426.52, 1957.61, 1543.4), fit=delta_grades.terraces)]),
        (5., [Panel("25_18", 1, 5.), Panel("25_18", 6, 12.057, site=(6424.08, 4726.29, 120.8)),
              Panel("25_18", 0, 5.), Panel("25_18", 5, 7.856, site=(6499.72, 4667.33, 58.8)),
              Panel("25_18", 4, 5.)]),
        (7., [Panel("21_18", 2, 7.), Panel("21_18", 0, 34.431, site=(5587.5, 4671.53, 70.8))]),
        (5.8, [Panel("22_13", 0, 5.8), gap("22_13", 6, (5714.24, 3393.86, 60.3)),
               Panel("22_13", 2, 5.8)]),
        (0., [Panel("22_13", 5, 0.), gap("22_12", 2, (5754.07, 3321.93, 58.7))]),
        (18.6, [Panel("21_14", 0, 18.6), gap("21_14", 8, (5488.7, 3638.15, 59.3)),
                gap("21_14", 11, (5494.17, 3643.31, 59.3)), Panel("21_14", 3, 18.6),
                gap("21_14", 12, (5564.69, 3698.43, 59.2)), Panel("21_14", 6, 18.6),
                gap("22_14", 0, (5635.02, 3723.45, 59.3)), gap("22_14", 3, (5642.39, 3724.93, 59.4)),
                Panel("22_14", 1, 18.6)]),
        (11.7, [Panel("21_14", 1, 11.7), Panel("21_14", 9, 12.158, site=(5499.6, 3677.23, 120.5)),
                Panel("21_14", 5, 13.57, site=(5553.13, 3712.95, 903.3)),
                gap("21_14", 10, (5612.16, 3739.21, 120.4)),
                Panel("21_14", 7, 12.756, site=(5626.85, 3743.4, 120.6)), Panel("22_14", 2, 11.7)]),
        (5.1, [Panel("23_18", 2, 5.1), gap("24_19", 0, (6180.69, 4866.45, 593.3))]),
        (55.24, [Panel("18_11", 1, 55.24), gap("17_11", 3, (4569.32, 2924.38, 1036.6))]),
    ],
    "vikendi": [
        (.2, [gap("3_18", 4, (784.28, 4857.78, 30.2)), gap("3_19", 0, (783.53, 4866.37, 57.9)),
              Panel("3_19", 1, .2), gap("3_19", 2, (792.31, 4888.94, 89.3)),
              gap("3_19", 3, (793.1, 4900.15, 30.3))]),
    ],
    "taego": [
        (3.6, [Panel("22_8", 0, 3.6), gap("22_7", 0, (5666.71, 1999.2, 2134.))]),
    ],
    "rondo": [
        (2.7, [Panel("26_24", 0, 2.7),
               Panel("27_24", 1, 5.2, site=(6945.56, 6244.11, 1408.1), fit=bay_grade.replace)]),
    ],
}


def _matches_site(plan, site):
    stats = plan.centroid.x, plan.centroid.y, plan.area
    return np.allclose(stats, site, rtol=0, atol=(.02, .02, .08))


def _supported(plan, level, field):
    x, z, east, south = plan.bounds
    xx, zz = np.mgrid[x:east:1., z:south:1.]
    points = np.stack((xx.ravel(), zz.ravel()), axis=1)
    interior = points[contains_xy(plan, *points.T)]
    raw = np.array([field.sample(*p, raw=True) for p in interior])
    return len(raw) >= 12 and np.count_nonzero(abs(raw-level) < .35) >= len(raw)*.55


def _source(ring, field):
    body = massing.deck_mesh({"decks": [ring]}, field)
    if not body.indices:
        return {}
    faces = np.asarray(body.positions, dtype="<f4")[body.indices].reshape(-1, 3, 3)
    return {"deck_0": faces}


def _unoccupied(views, plan, level):
    detail, far = views
    if footprint(detail, level).intersection(plan).area >= .05:
        return False
    # The far layer includes raised building caps. Only reject coincident
    # surfaces here, after checking the separate detail decks above.
    if far is None:
        return True
    coincident = far[np.all(abs(far[:, :, 1]-level) < .001, axis=1)]
    return footprint(coincident, level).intersection(plan).area < .05


def _valid(panel, plan, views, *, field, level):
    if not plan.is_valid or plan.area <= 0:
        return False
    if panel.site is not None and not _matches_site(plan, panel.site):
        return False
    if panel.old is None:
        if not _supported(plan, level, field):
            return False
        return _unoccupied(views, plan, level)
    return all(footprint(v, panel.old).buffer(.002).covers(plan) for v in views)


def _replace(panel, ring, level, *, field):
    before = _source(ring, field)
    if (panel.old is None) != (not before):
        return None
    if before and abs(before["deck_0"][:, :, 1].max()-panel.old) > .01:
        return None
    if panel.fit:
        new = panel.fit(ring, before.get("deck_0"), field)
    else:
        new = prism(Polygon(ring), bottom=level-massing.SLAB_M, top=level)
    return (panel, before, new) if new is not None and len(new) else None


def _line(snapshot, route, meshes):
    level, panels = route
    previous, swaps = None, []
    for panel in panels:
        rings = snapshot.jobs.get(panel.key, {}).get("decks", [])
        if panel.index >= len(rings):
            return []
        ring = rings[panel.index]
        plan = Polygon(ring)
        if not _valid(panel, plan, meshes(panel.key), field=snapshot.field, level=level):
            return []
        edges = set(segments(plan))
        if previous is not None and not edges.intersection(previous):
            return []
        previous = edges
        if panel.site is not None:
            swap = _replace(panel, ring, level, field=snapshot.field)
            if swap is None:
                return []
            swaps.append(swap)
    return swaps


def prepare(snapshot, overview):
    @lru_cache(maxsize=4)
    def meshes(key):
        detail = read_mesh(snapshot.detail(key))
        return detail.get("deck_0"), overview.get("City_"+key)

    scheduled = defaultdict(dict)
    for route in RUNS.get(snapshot.slug, ()):
        for panel, old, fresh in _line(snapshot, route, meshes):
            if panel.index in scheduled[panel.key]:
                raise ValueError("overlapping road repairs")
            scheduled[panel.key][panel.index] = (panel, old, fresh)
    meshes.cache_clear()
    return dict(scheduled)


def apply(rings, schedule, edits, *, report):
    _, notes, additions, horizons = edits
    for index, (panel, old, fresh) in schedule.items():
        layers = {"deck_0": fresh}
        additions["deck_0"].append(fresh)
        horizons.append((None, layers))
        parts = [dict(name="Road surface", key=f"{panel.key}/deck/{index}")]
        kind = "road_grade" if old else "road_link"
        if panel.fit is delta_grades.wall_approach:
            kind = "wall_approach"
        if panel.fit in (delta_grades.coast, delta_grades.terraces):
            kind = "road_terrace"
        notes.append(report(kind, parts, old, fresh=layers))
    return [ring for i, ring in enumerate(rings) if i not in schedule]

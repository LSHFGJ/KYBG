"""Fit new structures around the level of an existing, independently owned deck."""
import numpy as np
from shapely import polygons, union_all
from shapely.affinity import translate
from shapely.geometry import Polygon, LineString, box

# Limit reuse to horizontal top faces of the retained strip at the observed level.
LEVEL_EPS = .025


def footprint(faces, level, *, mesh=None):
    if faces is None or not len(faces):
        return Polygon()
    sheet = faces[np.all(abs(faces[:, :, 1] - level) < LEVEL_EPS, axis=1)]
    normal = np.cross(sheet[:, 1] - sheet[:, 0], sheet[:, 2] - sheet[:, 0])
    points = sheet[normal[:, 1] > 0, :, ::2]
    if not len(points):
        return Polygon()
    if mesh is not None:
        points = (points-mesh.origin[::2]) @ np.linalg.inv(mesh.basis[::2, ::2])
    return union_all(polygons(points))


def _section(road, z):
    section = road.intersection(LineString([(-14., z), (19.5, z)]))
    if section.geom_type != 'LineString' or section.is_empty:
        raise ValueError('missing lower road at the crossing')
    west, _, east, _ = section.bounds
    if not (-8 < west < -5 and 16 < east < 18.5):
        raise ValueError('unexpected lower road width or alignment')
    return z, west, east


def transverse(road, width, *, offset=0.):
    """Include every bend where the transverse road cuts the lower bridge."""
    if road.is_empty:
        return []
    road = translate(road, xoff=-offset)
    clip = road.intersection(box(-14., -width, 19.5, width))
    if clip.geom_type != 'Polygon' or clip.is_empty or clip.interiors:
        raise ValueError('unexpected intersection on the lower crossing')
    cuts = {z for _, z in clip.exterior.coords}
    sections = [_section(road, z) for z in sorted(cuts | {-width, 0., width})]
    return [(z, west+offset, east+offset) for z, west, east in sections]

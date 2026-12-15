"""Add sparse roof supports above verified lower-wall corner points."""
import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

from forms import Mesh

CORNER_X = 9.05
CORNER_Z = 14.75
CORNER_TOLERANCE = .16
SUPPORT_HALF_WIDTH = .05
HEIGHT_TOLERANCE = .03


def _roof(old, bottom):
    faces = old['roof_1']
    if not len(faces) or not np.isfinite(faces).all():
        raise ValueError('invalid roof')
    low, high = float(faces[:, :, 1].min()), float(faces[:, :, 1].max())
    if abs(low-bottom-3.89) > HEIGHT_TOLERANCE or abs(high-low-.32) > HEIGHT_TOLERANCE:
        raise ValueError('unexpected roof height')
    top = faces[np.all(abs(faces[:, :, 1]-high) < .002, axis=1)]
    return low, unary_union([Polygon(face[:, (0, 2)]) for face in top])


def _corners(body, faces, height):
    transform = np.asarray(body['transform'], dtype=float)
    inverse = np.linalg.inv(transform[:4].reshape(2, 2))
    points = faces[:, :, (0, 2)][abs(faces[:, :, 1]-height) < .002]
    local = (points-transform[4:]) @ inverse
    if not len(local):
        raise ValueError('missing wall top')
    corners = []
    for x, z in ((-CORNER_X, -CORNER_Z), (-CORNER_X, CORNER_Z),
                 (CORNER_X, -CORNER_Z), (CORNER_X, CORNER_Z)):
        distances = np.linalg.norm(local-[x, z], axis=1)
        index = int(np.argmin(distances))
        if distances[index] > CORNER_TOLERANCE:
            raise ValueError('missing corner')
        corners.append(local[index])
    return corners


def supports(body, old, bottom):
    try:
        roof, coverage = _roof(old, bottom)
        corners = _corners(body, old['wall_0'], bottom)
        mesh = Mesh(body)
        for x, z in corners:
            world = np.array([x, z]) @ mesh.basis[(0, 2), :][:, (0, 2)] + mesh.origin[(0, 2),]
            if coverage.boundary.distance(Point(world)) < .08 or not coverage.covers(Point(world)):
                return None
            w = SUPPORT_HALF_WIDTH
            mesh.box((x-w, bottom-mesh.origin[1], z-w),
                     (x+w, roof-mesh.origin[1], z+w))
        return mesh.faces('wall_0')
    except (KeyError, ValueError, TypeError, IndexError, np.linalg.LinAlgError):
        return None

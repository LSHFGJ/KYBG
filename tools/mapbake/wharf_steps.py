"""Report lost stair contacts around revised waterfront structures."""
from collections import defaultdict
import math

import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
from tiled_pipeline import architecture
from tiled_pipeline.resources import bounds, parse_key

from mesh_io import read_mesh

HEIGHT_TOLERANCE = .1
FLAT_TOLERANCE = .02
MIN_AREA = 1.
MIN_WIDTH = .5
SEARCH_RADIUS = 5.
CONTACT_M = .1
SITES = {"port", "causeway", "east_quay", "quay", "seawall", "harbour", "urban_span"}


def _stair_faces(node):
    if node.get('role') != 'stair' or not node.get('audit', {}).get('source'):
        return None
    mesh = node.get('mesh')
    if mesh is None:
        return None
    try:
        positions = np.asarray(mesh.positions, dtype=float).reshape(-1, 3)
        indices = np.asarray(mesh.indices, dtype=int)
        if not len(indices) or len(indices) % 3 or indices.min() < 0:
            return None
        faces = positions[indices].reshape(-1, 3, 3)
    except (ValueError, IndexError, TypeError):
        return None
    return faces if np.isfinite(faces).all() else None


def _top(faces):
    height = float(faces[:, :, 1].max())
    flat = np.ptp(faces[:, :, 1], axis=1) <= FLAT_TOLERANCE
    near = np.min(faces[:, :, 1], axis=1) >= height - FLAT_TOLERANCE
    polygons = [Polygon(face[:, (0, 2)]) for face in faces[flat & near]]
    shape = unary_union([p for p in polygons if p.area > 1e-6])
    return height, shape


def _candidates(layers, top):
    lowx, lowz, highx, highz = top.buffer(SEARCH_RADIUS).bounds
    for name, values in layers.items():
        if name.split('_', 1)[0] not in ('slab', 'deck', 'wall', 'roof', 'balcony'):
            continue
        faces = np.asarray(values, dtype=float).reshape(-1, 3, 3)
        if not len(faces):
            continue
        flat = np.ptp(faces[:, :, 1], axis=1) <= FLAT_TOLERANCE
        normal = np.cross(faces[:, 1] - faces[:, 0], faces[:, 2] - faces[:, 0])
        near = ((faces[:, :, 0].max(axis=1) >= lowx) &
                (faces[:, :, 0].min(axis=1) <= highx) &
                (faces[:, :, 2].max(axis=1) >= lowz) &
                (faces[:, :, 2].min(axis=1) <= highz))
        for face in faces[flat & (normal[:, 1] > 1e-6) & near]:
            yield name, face


def _width(polygon):
    coords = np.asarray(polygon.minimum_rotated_rectangle.exterior.coords)
    return float(np.linalg.norm(np.diff(coords, axis=0), axis=1).min())


def _surfaces(layers, top):
    groups = defaultdict(list)
    for name, face in _candidates(layers, top):
        polygon = Polygon(face[:, (0, 2)])
        if polygon.area > 1e-6:
            groups[name, round(float(face[:, 1].mean()), 2)].append(polygon)
    for (name, height), polygons in groups.items():
        merged = unary_union(polygons)
        for part in getattr(merged, 'geoms', (merged,)):
            if part.geom_type == 'Polygon' and part.area >= MIN_AREA and _width(part) >= MIN_WIDTH:
                yield name, height, part


def inspect_stair(node, layers, *, sea_level):
    """Report source, top height, nearest landing and overlapping overhead face.

    Horizontal upward faces are grouped by height and connected footprint. The
    result is diagnostic only: it does not establish an opening or a repair.
    """
    faces = _stair_faces(node)
    if faces is None or not math.isfinite(sea_level):
        return None
    height, top = _top(faces)
    if top.is_empty:
        return None
    contacts, overhead = [], []
    for name, level, surface in _surfaces(layers, top):
        distance = top.distance(surface)
        if abs(level - height) <= HEIGHT_TOLERANCE and distance <= SEARCH_RADIUS:
            contacts.append((distance, name))
        if level > height + HEIGHT_TOLERANCE and surface.intersects(top):
            overhead.append((level, name))
    contact = min(contacts, default=(None, None))
    cover = min(overhead, default=(None, None))
    center = top.centroid
    return {'source': node['audit']['source'], 'top_m': height,
            'top_center': (center.x, center.y), 'submerged': height < sea_level,
            'contact_m': contact[0], 'contact_layer': contact[1],
            'overhead_m': cover[0], 'overhead_layer': cover[1]}


def _connected(record):
    return record is not None and record["contact_m"] is not None and record["contact_m"] <= CONTACT_M


def compare(node, old, new, *, sea_level):
    before = inspect_stair(node, old, sea_level=sea_level)
    if not _connected(before):
        return None
    now = inspect_stair(node, new, sea_level=sea_level)
    if now is None or _connected(now):
        return None
    x, z = now["top_center"]
    distance = now["contact_m"]
    text = f"Stair top at {now['top_m']:.2f} m lost contact with a level surface on this tile."
    text += " No replacement within 5 m." if distance is None else f" Nearest landing is {distance:.2f} m away."
    if now["submerged"]:
        text += " The stair is below sea level."
    return dict(uid=now["source"], kind="stair landing", model="Stair",
                x=round(x, 1), z=round(z, 1), reason=text,
                distance_m=round(distance, 2) if distance is not None else None,
                status="context" if now["submerged"] else "review")


def owner(row, reports):
    for note in reports:
        x0, _, z0, x1, _, z1 = note["bounds_m"]
        if x0-SEARCH_RADIUS <= row["x"] <= x1+SEARCH_RADIUS and z0-SEARCH_RADIUS <= row["z"] <= z1+SEARCH_RADIUS:
            return note["uid"]
    return None


def linked(row, key, reports, *, links):
    uid = owner(row, reports)
    if uid is None:
        return None
    return dict(row, tile=key, comparison=links[key, uid])


def _contacts(snapshot, key, folder):
    layers = read_mesh(snapshot.detail(key))
    if not any(name.startswith("stair_") for name in layers):
        return
    path = folder / "models" / "tiles" / (key + ".glb")
    if not path.is_file():
        return
    new = read_mesh(path.read_bytes())
    box = bounds(parse_key(key), snapshot.field.origin)
    data = architecture.realize(snapshot.jobs[key], snapshot.models, box)
    nodes = architecture.geometry(data, snapshot.field)["nodes"]
    seen = set()
    for node in nodes:
        if node["role"] != "stair":
            continue
        note = compare(node, layers, new, sea_level=snapshot.manifest["sea_level_m"])
        if note and note["uid"] not in seen:
            seen.add(note["uid"])
            yield note


def lost_contacts(snapshot, folder, changes, *, links):
    if snapshot.manifest.get("sea_level_m") is None:
        return
    for key, group in changes.items():
        reports = [r for r in group if r["kind"] in SITES]
        if not reports:
            continue
        for row in _contacts(snapshot, key, folder):
            result = linked(row, key, reports, links=links)
            if result:
                yield result

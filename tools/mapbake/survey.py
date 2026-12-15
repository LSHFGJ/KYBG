"""Independent vertical samples in the published triangles, in world metres."""
import numpy as np

from mesh_io import read_mesh

EMPTY = np.empty((0, 3, 3), dtype="<f4")
# Test the centre and four inset corners, not the axis-aligned world envelope.
PROBES = np.array([[.5, .5], [.28, .28], [.72, .28], [.28, .72], [.72, .72]])
MIN_FOOTPRINT = 45
MIN_RISE = 3
CONFLICT = 4
ABOVE = "Roof samples above source peak"
SURFACE_BAND = .25
EPS = 1e-6


def samples(model, row):
    x, z, _, east, south, _ = model["bbox"]
    local = [x, z] + PROBES * [east-x, south-z]
    return local @ np.array(row[1:5]).reshape(2, 2) + row[5:7]


def heights(faces, points):
    """Highest intersection, including edges. Ignore vertical and zero-area faces."""
    if not len(faces):
        return np.full(len(points), -np.inf)
    a, b, c = faces.astype(float).transpose(1, 0, 2)
    u, v = b-a, c-a
    det = u[:, 0]*v[:, 2] - v[:, 0]*u[:, 2]
    valid = np.abs(det) > EPS
    det[~valid] = 1
    x = points[:, 0, None] - a[:, 0]
    z = points[:, 1, None] - a[:, 2]
    s = (x*v[:, 2] - z*v[:, 0]) / det
    t = (z*u[:, 0] - x*u[:, 2]) / det
    hit = valid & (s >= -EPS) & (t >= -EPS) & (s+t <= 1+EPS)
    return np.where(hit, a[:, 1]+s*u[:, 1]+t*v[:, 1], -np.inf).max(axis=1)


def absent(layers, points, top):
    for key, faces in layers.items():
        if key.lower() == "ground":
            continue
        near = np.max(abs(faces[:, :, 1]-top), axis=1) < SURFACE_BAND
        if np.isfinite(heights(faces[near], points)).any():
            return False
    return True


def check_roof(values, peak):
    if not np.isfinite(values).any():
        return "No roof hit at five interior samples in the owner tile."
    high = values[np.isfinite(values)] - peak
    if np.count_nonzero(high >= CONFLICT) > len(values)/2:
        return f"{ABOVE} by a median {np.median(high):.1f} m."
    if np.count_nonzero(high <= -CONFLICT) > len(values)/2:
        return f"Roof samples below source peak by a median {-np.median(high):.1f} m."
    return None


def _eligible(m):
    if m.get("kind") != "building" or not m.get("roof") or not m.get("floors"):
        return False
    x, z, y, east, south, top = m["bbox"]
    return (east-x)*(south-z) >= MIN_FOOTPRINT and top-y >= MIN_RISE


def _conflicts(context, raw, mesh):
    roofs = [f for k, f in mesh.items() if k.startswith("roof_")]
    faces = np.concatenate(roofs) if roofs else EMPTY
    lo, hi = faces.min(axis=1)[:, ::2], faces.max(axis=1)[:, ::2]
    models, eligible = context
    for uid, row in raw.get("instances", []):
        if row[0] not in eligible:
            continue
        model = models[row[0]]
        points = samples(model, row)
        possible = ((lo <= points.max(axis=0)) & (hi >= points.min(axis=0))).all(axis=1)
        hit = heights(faces[possible], points)
        reason = check_roof(hit, row[7]+model["bbox"][5])
        yield uid, model["name"], points[0], reason


def inspect_tiles(snapshot, revised, *, scan=None):
    """Scan every source GLB and use the replacement mesh when available."""
    context = snapshot.models, {k for k, m in snapshot.models.items() if _eligible(m)}
    count, findings = 0, []
    for key, raw in sorted(snapshot.jobs.items()):
        blob = snapshot.detail(key)
        path = revised / "tiles" / (key + ".glb")
        mesh = read_mesh(path.read_bytes() if path.is_file() else blob)
        if not all(np.isfinite(faces).all() for faces in mesh.values()):
            raise ValueError(f"non-finite triangle in {key}")
        if scan is not None:
            scan.add(mesh)
        for uid, name, point, reason in _conflicts(context, raw, mesh):
            count += 1
            if reason:
                findings.append(dict(tile=key, uid=uid, kind="roof sample", model=name,
                                     status="review", x=round(float(point[0]), 1),
                                     z=round(float(point[1]), 1), reason=reason))
    return count, findings

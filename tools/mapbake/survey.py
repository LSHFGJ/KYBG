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
BUNKER = "SM_Summerland_Bunker_Small_01"
OPEN_DOCKS = {f"SM_Tiger_Shipyard_Tiger_Dock0{i}" for i in range(1, 6)}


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


def _shared_cap(snapshot, raw, row, *, hits):
    # Stairs may be standalone. Match the placed shell, not a group maximum.
    shells = [other for _, other in raw.get("instances", ())
              if snapshot.models[other[0]]["name"] == BUNKER
              and np.allclose(row[1:8], other[1:8], atol=.015, rtol=0)]
    if len(shells) != 1:
        return None
    shell, = shells
    top = shell[7] + snapshot.models[shell[0]]["bbox"][5]
    # The measured low dome falls away from the centre at all four shoulders.
    if abs(hits[0]-top) > .15 or not np.all((hits >= top-.45) & (hits <= top+.12)):
        return None
    sampled = snapshot.field.sample(*row[5:7], raw=True)
    if np.isclose(sampled, top, atol=.4, rtol=0):
        return "All probes match the overlying bunker and the surface grid confirms its top."
    return None


def component_reason(snapshot, raw, row, *, hits, mesh):
    model = snapshot.models[row[0]]
    if snapshot.slug == "karakin" and model["name"] in (BUNKER+"_Shaft", BUNKER+"_SpiralStairs"):
        return _shared_cap(snapshot, raw, row, hits=hits)
    if snapshot.slug != "taego" or model["name"] not in OPEN_DOCKS:
        return None
    if np.isfinite(hits).any():
        return None
    points = samples(model, row)
    level = row[7] + model["bbox"][5]
    deck = heights(mesh.get("deck_0", EMPTY), points)
    if np.allclose(deck, level, atol=.15, rtol=0):
        return "Open dock. All five probes match the placed platform height."
    return None


def _conflicts(context, raw, mesh):
    roofs = [f for k, f in mesh.items() if k.startswith("roof_")]
    faces = np.concatenate(roofs) if roofs else EMPTY
    lo, hi = faces.min(axis=1)[:, ::2], faces.max(axis=1)[:, ::2]
    snapshot, eligible = context
    for uid, row in raw.get("instances", []):
        if row[0] not in eligible:
            continue
        model = snapshot.models[row[0]]
        points = samples(model, row)
        possible = ((lo <= points.max(axis=0)) & (hi >= points.min(axis=0))).all(axis=1)
        hit = heights(faces[possible], points)
        reason = check_roof(hit, row[7]+model["bbox"][5])
        note = component_reason(snapshot, raw, row, hits=hit, mesh=mesh) if reason else None
        yield uid, model["name"], points[0], reason, note


def inspect_tiles(snapshot, revised, *, scan=None):
    """Scan every source GLB and use the replacement mesh when available."""
    context = snapshot, {k for k, m in snapshot.models.items() if _eligible(m)}
    count, findings = 0, []
    for key, raw in sorted(snapshot.jobs.items()):
        blob = snapshot.detail(key)
        path = revised / "tiles" / (key + ".glb")
        mesh = read_mesh(path.read_bytes() if path.is_file() else blob)
        if not all(np.isfinite(faces).all() for faces in mesh.values()):
            raise ValueError(f"non-finite triangle in {key}")
        if scan is not None:
            scan.add(mesh)
        for uid, name, point, reason, note in _conflicts(context, raw, mesh):
            count += 1
            if reason:
                findings.append(dict(tile=key, uid=uid, model=name,
                                     kind="component sample" if note else "roof sample",
                                     status="context" if note else "review",
                                     x=round(float(point[0]), 1), z=round(float(point[1]), 1),
                                     reason=f"{note} {reason}" if note else reason))
    return count, findings

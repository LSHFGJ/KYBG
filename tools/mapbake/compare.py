"""Build an offline map comparison from original and replacement detail tiles."""
from base64 import b64encode
from collections import defaultdict
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import struct
import zlib

import numpy as np

from glb_mesh import TILE_SIZE
from mesh_io import read_mesh


TEMPLATE = Path(__file__).with_suffix(".html")
ANCHOR = "__SCENES__"
STYLES = "__STYLES__"
SEA_LEVEL = -2.2
# Single faces and quads (including water) need no decompression stream.
INLINE_TRIANGLES = 2
# Include nearby owners of geometry extending across a tile boundary.
OWNER_MARGIN = 64
ROLES = {"ground", "wall", "slab", "roof", "stair", "balcony", "yard", "rock", "deck"}


@dataclass(frozen=True)
class Site:
    title: str
    center: tuple[int, int, int]
    width: int
    yaw: int
    pitch: int
    # Horizontal crop radii in world axes, independent of camera rotation.
    reach: tuple[int, int]
    owner: str | None = None
    overview: bool = False
    section: bool = False

    def bounds(self):
        x, _, z = self.center
        dx, dz = self.reach
        return x - dx, z - dz, x + dx, z + dz


SITES = (
    Site("Boatyard · Overview", (3469, 22, 3147), width=360, yaw=-27, pitch=34, reach=(205, 179)),
    Site("Boatyard · Gantry crane", (3472, 48, 3108), width=168, yaw=-24, pitch=19, reach=(80, 68)),
    Site("Boatyard · East warehouse", (3513, 6, 3221), width=62, yaw=-12, pitch=25, reach=(58, 66)),
    Site("Boatyard · South warehouse", (3408, 8, 3233), width=115, yaw=29, pitch=30, reach=(62, 60)),
    Site("Military Island · East bridge", (5518, 13, 5560), width=550, yaw=77, pitch=22, reach=(96, 280)),
    Site("Military Island · West bridge", (3535, 13, 5694), width=645, yaw=-58, pitch=23, reach=(236, 261)),
    Site("Georgopol · Main bridge", (1578, 13, 2485), width=530, yaw=68, pitch=23, reach=(107, 250)),
    Site("Boatyard · North road bridge", (3457, 2, 2970), width=148, yaw=-49, pitch=28, reach=(74, 72)),
)


def tile_range(low, high, origin):
    return range((low - origin - OWNER_MARGIN) // TILE_SIZE,
                 (high - origin + OWNER_MARGIN) // TILE_SIZE + 1)


def nearby(path, bounds):
    west, north, east, south = bounds
    try:
        mesh = read_mesh(path.read_bytes())
    except (struct.error, KeyError, ValueError) as exc:
        raise ValueError(f"Cannot read comparison tile {path}: {exc}") from exc
    for name, triangles in mesh.items():
        prefix = name.partition("_")[0].lower()
        role = {"city": "wall", "low": "ground"}.get(prefix, prefix)
        if role not in ROLES:
            continue
        # Keep long spans crossing the crop even if all three vertices are outside.
        x, z = triangles[:, :, 0], triangles[:, :, 2]
        keep = ((x.max(axis=1) >= west) & (x.min(axis=1) <= east)
                & (z.max(axis=1) >= north) & (z.min(axis=1) <= south))
        if keep.any():
            yield role, triangles[keep]


def water(bounds, sea_level):
    west, north, east, south = bounds
    nw, ne = (west, sea_level, north), (east, sea_level, north)
    sw, se = (west, sea_level, south), (east, sea_level, south)
    return np.array([[nw, sw, se], [nw, se, ne]], dtype="<f4")


def encode(parts):
    xyz = np.concatenate(parts).astype("<f4", copy=False)
    if not np.isfinite(xyz).all():
        raise ValueError("Non-finite comparison geometry")
    if len(xyz) <= INLINE_TRIANGLES:
        return b64encode(xyz.tobytes()).decode("ascii")
    return {"deflate": b64encode(zlib.compress(xyz.tobytes())).decode("ascii")}


def _files(bounds, origin, site):
    if site and site.overview:
        return [Path("overview_terrain.glb")]
    west, north, east, south = bounds
    cells = set(product(tile_range(west, east, origin), tile_range(north, south, origin)))
    if site and site.owner:
        cells.add(tuple(map(int, site.owner.split("_"))))
    return [Path("tiles") / f"{x}_{z}.glb" for x, z in sorted(cells)]


def layers(source, revised, bounds, *, sea_level, origin, site=None):
    before, after = defaultdict(list), defaultdict(list)
    for tile in _files(bounds, origin, site):
        original, replacement = source / tile, revised / tile
        parts = list(nearby(original, bounds)) if original.is_file() else []
        for role, values in parts:
            before[role].append(values)
        # A replacement owns the whole tile, including any deleted nodes.
        updated = nearby(replacement, bounds) if replacement.is_file() else parts
        for role, values in updated:
            after[role].append(values)
    if not before:
        raise ValueError(f"No original geometry within {bounds}")
    if sea_level is not None:
        before["water"] = after["water"] = [water(bounds, sea_level)]
    return [{role: encode(parts) for role, parts in groups.items()} for groups in (before, after)]


def scene(site, source, revised, *, sea_level, origin):
    before, after = layers(source, revised, site.bounds(), sea_level=sea_level, origin=origin, site=site)
    x, _, z = site.center
    note = f"E {x} m · S {z} m · Approximate models with a shared camera."
    if before == after:
        note += " Both views contain the same geometry."
    # A null block reuses this crop's original role. Absent keys remain deletions.
    for role, block in after.items():
        if isinstance(block, dict) and block == before.get(role):
            after[role] = None
    return {"title": site.title, "note": note, "center": site.center, "width": site.width,
            "section": site.section, "yaw": site.yaw, "pitch": site.pitch,
            "before": before, "after": after}


def page_template():
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(ANCHOR) != 1 or template.count(STYLES) != 1:
        raise ValueError("Expected one placeholder each for comparison data and styles")
    css = TEMPLATE.with_suffix(".css").read_text(encoding="utf-8")
    return template.replace(STYLES, css).split(ANCHOR)


def write_comparison(source: Path, revised: Path, output: Path, *, sites=None,
                     sea_level: float | None = SEA_LEVEL, origin: int = 0) -> None:
    """Compare ordered world-space sites. The tile origin applies to both axes."""
    prefix, suffix = page_template()
    locations = SITES if sites is None else sites
    views = [scene(site, source, revised, sea_level=sea_level, origin=origin) for site in locations]
    if sites is None and views:
        # The original Boatyard overview has a hand-tuned camera.
        views[0].update(pan=[-0.025, 0.045], zoom=1.12)
    with output.open("x", encoding="utf-8") as page:
        page.write(prefix)
        for chunk in json.JSONEncoder(separators=(",", ":"), allow_nan=False).iterencode(views):
            page.write(chunk.replace("<", r"\u003c"))
        page.write(suffix)

"""Build an offline Erangel comparison from original and replacement detail tiles."""
from base64 import b64encode
from collections import defaultdict
from dataclasses import dataclass
from itertools import product
import json
from pathlib import Path
import struct

import numpy as np

from glb_mesh import TILE_SIZE
from mesh_io import read_mesh


TEMPLATE = Path(__file__).with_suffix(".html")
ANCHOR = "__SCENES__"
SEA_LEVEL = -2.2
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


def tile_range(low, high):
    return range((low - OWNER_MARGIN) // TILE_SIZE, (high + OWNER_MARGIN) // TILE_SIZE + 1)


def nearby(path, bounds):
    west, north, east, south = bounds
    try:
        mesh = read_mesh(path.read_bytes())
    except (struct.error, KeyError, ValueError) as exc:
        raise ValueError(f"Cannot read comparison tile {path}: {exc}") from exc
    for name, triangles in mesh.items():
        role = name.partition("_")[0].lower()
        if role not in ROLES:
            continue
        # Keep long spans crossing the crop even if all three vertices are outside.
        x, z = triangles[:, :, 0], triangles[:, :, 2]
        keep = ((x.max(axis=1) >= west) & (x.min(axis=1) <= east)
                & (z.max(axis=1) >= north) & (z.min(axis=1) <= south))
        if keep.any():
            yield role, triangles[keep]


def water(bounds):
    west, north, east, south = bounds
    nw, ne = (west, SEA_LEVEL, north), (east, SEA_LEVEL, north)
    sw, se = (west, SEA_LEVEL, south), (east, SEA_LEVEL, south)
    return np.array([[nw, sw, se], [nw, se, ne]], dtype="<f4")


def encode(parts):
    xyz = np.concatenate(parts).astype("<f4", copy=False)
    if not np.isfinite(xyz).all():
        raise ValueError("Non-finite comparison geometry")
    return b64encode(xyz.tobytes()).decode("ascii")


def layers(source, revised, bounds):
    before, after = defaultdict(list), defaultdict(list)
    west, north, east, south = bounds
    for x, z in product(tile_range(west, east), tile_range(north, south)):
        tile = Path("tiles") / f"{x}_{z}.glb"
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
    before["water"] = after["water"] = [water(bounds)]
    return [{role: encode(parts) for role, parts in groups.items()} for groups in (before, after)]


def scene(site, source, revised):
    before, after = layers(source, revised, site.bounds())
    x, _, z = site.center
    note = f"E {x} m · S {z} m · Approximate models with a shared camera."
    if before == after:
        note += " Both views contain the same geometry."
    return {"title": site.title, "note": note, "center": site.center, "width": site.width,
            "yaw": site.yaw, "pitch": site.pitch, "before": before, "after": after}


def write_comparison(source: Path, revised: Path, output: Path) -> None:
    """Write a self-contained HTML file without changing either tile directory."""
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count(ANCHOR) != 1:
        raise ValueError("Expected one comparison data placeholder")
    prefix, suffix = template.split(ANCHOR)
    views = [scene(site, source, revised) for site in SITES]
    with output.open("x", encoding="utf-8") as page:
        page.write(prefix)
        for chunk in json.JSONEncoder(separators=(",", ":"), allow_nan=False).iterencode(views):
            page.write(chunk.replace("<", r"\u003c"))
        page.write(suffix)

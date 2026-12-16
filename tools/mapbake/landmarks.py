"""Attach the closest local map label without inferring location boundaries."""
import json
from math import hypot, isfinite


def _within(value, lo, hi):
    return type(value) in (int, float) and isfinite(value) and lo <= value <= hi


def read_places(path, extent):
    west, north, east, south = extent
    rows = json.loads(path.read_bytes())
    if not isinstance(rows, list):
        raise ValueError(f"expected a list of places in {path}")
    result = []
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ValueError(f"invalid place {index} in {path}")
        name, x, z = row.get("name"), row.get("x"), row.get("y")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"invalid place name at {path} [{index}]")
        if not _within(x, west, east) or not _within(z, north, south):
            raise ValueError(f"place {index} outside map in {path}")
        result.append((name.strip(), x, z))
    return result


def annotate(findings, places):
    if not places:
        return
    for row in findings:
        distance, name = min((hypot(row["x"]-x, row["z"]-z), name)
                             for name, x, z in places)
        row.update(landmark=name, landmark_m=round(distance))

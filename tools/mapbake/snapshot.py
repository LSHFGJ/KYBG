"""Screen the original component families before any replay or mesh edits."""
from hashlib import sha256
import json
import re

from tiled_pipeline import checkpoints, packed_map
from tiled_pipeline.model_blocks import read_slice

from rebuild import classify
from rules import SUPPORT, extras


def tile_name(key):
    if not re.fullmatch(r"[0-9]+_[0-9]+", key):
        raise ValueError(f"invalid tile id {key}")
    return key


def _warehouse_checks(names):
    if any("boat" in n or "generator" in n for n in names):
        yield "mixed_warehouse"
    if any("roof_sheet" in n for n in names):
        yield "check_roof_pitch"


def _suspicions(names, has_deck):
    checks = []
    if not has_deck and any("bridge" in n for n in names):
        checks.append("bridge_without_deck")
    if any("crane" in n for n in names):
        checks.append("crane_as_building")
    if any("warehouse" in n for n in names):
        checks.extend(_warehouse_checks(names))
    return checks


def review(parts, *, has_deck, slug="erangel", extra=False):
    """Flag source conflicts for review. Only known groups get a rebuild proposal."""
    checks = _suspicions({p["name"].lower() for p in parts}, has_deck)
    kind = SUPPORT.get(slug, "walkway") if extra else classify(parts, slug=slug)
    if not checks and not kind:
        return None
    xs, zs = zip(*(p["transform"][4:] for p in parts))
    return dict(checks=checks, proposal=kind, models=sorted({p["name"] for p in parts}),
                pivots_m=[min(xs), min(zs), max(xs), max(zs)])


def families(raw, models, slug):
    instances = {uid: dict(name=models[row[0]]["name"], transform=row[1:7], key=uid,
                           model=row[0], origin_height_m=row[7],
                           local_bounds_m=models[row[0]].get("bbox"))
                 for uid, row in raw.get("instances", [])}
    for family in raw.get("families", []):
        yield [instances[uid] for uid in family], False
    independent = extras(slug, instances.values(), raw.get("families", []))
    if independent:
        yield independent, True


class Snapshot:
    def __init__(self, root, source):
        sealed = checkpoints.checked(root / "prepass.json")
        data = checkpoints.load_prepass(root, sealed["signature"])
        if data is None:
            raise ValueError("incomplete or inconsistent bake checkpoint")
        manifest = json.loads((source / "manifest.json").read_bytes())
        self.manifest = manifest
        self.slug = manifest["slug"]
        self.source = source
        self.tiles = {tile_name(t["id"]): t for t in manifest["tiles"]}
        self.jobs = {tile_name(j["id"]): packed_map.read_job(root, j["span"]) for j in data["jobs"]}
        if self.tiles.keys() != self.jobs.keys() or len(self.tiles) != len(manifest["tiles"]):
            raise ValueError("tile set differs between checkpoint and manifest")
        self.field = packed_map.open_field(root, data["field"])
        self.models = {}
        for span in data["models"]["blocks"].values():
            self.models.update(read_slice(root / "models.pack", span))
        self.overview = (source / "overview_terrain.glb").read_bytes()
        if sha256(self.overview).hexdigest() != data["overview"]["sha256"]:
            raise ValueError("overview mismatch")

    def detail(self, key):
        blob = (self.source / "tiles" / (tile_name(key) + ".glb")).read_bytes()
        if sha256(blob).hexdigest() != self.tiles[key]["sha256"]:
            raise ValueError(f"source checksum mismatch in {key}")
        return blob

    def inspect(self):
        results = []
        for key, raw in sorted(self.jobs.items()):
            deck = bool(self.tiles[key]["node_counts"].get("deck"))
            for family, extra in families(raw, self.models, self.slug):
                note = review(family, has_deck=deck, slug=self.slug, extra=extra)
                if note:
                    results.append(dict(tile=key, uid=min(p["key"] for p in family), **note))
        return results

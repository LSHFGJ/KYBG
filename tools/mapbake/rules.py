"""Whitelist the map and family together. Never replace arbitrary neighbours."""
from collections import Counter

import city_cranes
import dam_complex
import desert_caps
import desert_halls
import desert_spans
import dock_complex
import dock_frames
import jungle_spans
import karakin_forms
import pitched
import plant_houses
import port_slabs
import river_spans
import shelf_halls
import snow_spans
import volcano_halls
import yard_frames

from bridges import STAIRS
from buildings import SMALL


COMPONENTS = {"desert_span": desert_spans, "jungle_span": jungle_spans,
              "gantry": yard_frames, "dock_crane": dock_frames}
REPAIRS = {"panel_roof": desert_halls, "greenhouse": plant_houses,
           "shelf_floor": shelf_halls, "tower_crane": city_cranes, "gable": pitched}
COMPLEXES = {"harbour": dock_complex, "seawall": karakin_forms, "dam": dam_complex, "shed": desert_caps,
             "shared_slab": volcano_halls,
             "river_span": river_spans, "port": port_slabs, "snow_span": snow_spans}
SUPPORT = {"miramar": "desert_span", "sanhok": "jungle_span"}
WAREHOUSE = "SM_Chimera_Local_Warehouse_01"
PANELS = {WAREHOUSE: 1, WAREHOUSE+"_Roof": 1, WAREHOUSE+"_Roof_01": 16,
          WAREHOUSE+"_Roof_02": 8, WAREHOUSE+"_Roof_03": 4}


def special(slug, parts):
    if slug == "paramo" and Counter(p["name"] for p in parts) == PANELS:
        return "overview_roof"
    if slug == "erangel" and _hall(parts):
        return "warehouse"
    for group in (COMPONENTS, REPAIRS, COMPLEXES):
        for key, template in group.items():
            if template.matches(slug, parts):
                return key
    return None


def _hall(parts):
    names = [p["name"] for p in parts]
    return (names.count(SMALL) == 1 and SMALL+"_metal01" in names
            and all(n in (SMALL, SMALL+"_metal01") or n.startswith("SM_Baltic_Roof_Sheet_")
                    for n in names))


def extras(slug, instances, families):
    if slug == "erangel":
        match = STAIRS.__contains__
    elif slug in SUPPORT:
        match = COMPONENTS[SUPPORT[slug]].belongs
    else:
        return []
    grouped = {uid for group in families for uid in group}
    return [p for p in instances if match(p["name"]) and p["key"] not in grouped]


def replacement(kind, parts, old, *, field, fallback):
    if kind == "overview_roof":
        return old if any(k.startswith("roof_") for k in old) else None
    if kind in ("desert_span", "jungle_span"):
        return COMPONENTS[kind].build(parts, field=field)
    if kind in COMPONENTS:
        return COMPONENTS[kind].build(parts)
    if kind in REPAIRS:
        return REPAIRS[kind].build(parts, old)
    if kind in COMPLEXES:
        return COMPLEXES[kind].build(parts, old, field)
    return fallback(parts)

"""Whitelist the map and family together. Never replace arbitrary neighbours."""
from collections import Counter

import adjacent_floors
import alpine_plates
import apartment_caps
import bungalow_roofs
import bungalow_wings
import cottage_roofs
import castle_spans
import city_cranes
import city_spans
import courtyard_plates
import dam_complex
import delta_spans
import desert_caps
import desert_halls
import desert_spans
import desert_storeys
import dock_complex
import dock_frames
import east_quay
import factory_caps
import farm_sheds
import frost_halls
import hangar_roofs
import harbor_cranes
import industrial_halls
import jungle_spans
import karakin_forms
import long_spans
import lucerne_spans
import mill_plates
import minor_crossings
import pitched
import plant_houses
import porch_floors
import port_slabs
import prison_sheds
import residential_rows
import river_spans
import ruin_caps
import rural_houses
import shack_lintels
import shelf_halls
import ship_parts
import shipyard_plates
import shipyard_quay
import silo_caps
import snow_spans
import steel_plates
import storage_roofs
import tenement_plates
import tent_roofs
import thatched_roofs
import tiger_frames
import town_caps
import town_spans
import volcano_halls
import winter_attics
import winter_glass
import winter_storeys
import yard_frames

from bridges import STAIRS
from buildings import SMALL


COMPONENTS = {"desert_span": desert_spans, "jungle_span": jungle_spans,
              "gantry": yard_frames, "dock_crane": dock_frames}
REPAIRS = {"panel_roof": desert_halls, "greenhouse": plant_houses,
           "shelf_floor": shelf_halls, "tower_crane": city_cranes, "gable": pitched}
COMPLEXES = {
    "harbour": dock_complex, "seawall": karakin_forms, "dam": dam_complex, "shed": desert_caps,
    "shared_slab": volcano_halls, "port": port_slabs, "quay": shipyard_quay,
    "river_span": river_spans, "snow_span": snow_spans, "long_span": long_spans,
    "minor_span": minor_crossings, "castle_span": castle_spans, "east_quay": east_quay,
    "prison": prison_sheds,
    "town_span": town_spans, "lucerne_span": lucerne_spans, "delta_span": delta_spans,
    "city_span": city_spans,
    "tiger_crane": tiger_frames, "harbor_crane": harbor_cranes, "apartment": apartment_caps,
    "farm_shed": farm_sheds, "silos": silo_caps, "glass_panels": winter_glass,
    "rural_house": rural_houses, "hangar": hangar_roofs, "tent": tent_roofs,
    "town_roof": town_caps, "mill_floor": mill_plates, "desert_floor": desert_storeys,
    "snow_hall": frost_halls, "porch": porch_floors, "shack": shack_lintels,
    "storage_roof": storage_roofs, "shipyard_floor": shipyard_plates,
    "bungalow": bungalow_roofs, "thatch": thatched_roofs, "cottage": cottage_roofs,
    "ruin_roof": ruin_caps, "adjacent_floor": adjacent_floors,
    "warehouse_floor": steel_plates, "courtyard_floor": courtyard_plates,
    "tenement_floor": tenement_plates,
}
# A single group cannot establish that the opposite slope exists.
PLANNED = {"bungalow_wing": bungalow_wings}
# These repairs must also account for doors, fixtures and adjacent details.
WITH_GROUP = {
    "row_roof": residential_rows, "industrial_halls": industrial_halls,
    "factory": factory_caps, "ship_part": ship_parts,
    "alpine_floor": alpine_plates, "attic_floor": winter_attics, "winter_floor": winter_storeys,
}
SUPPORT = {"miramar": "desert_span", "sanhok": "jungle_span"}
WAREHOUSE = "SM_Chimera_Local_Warehouse_01"
PANELS = {WAREHOUSE: 1, WAREHOUSE+"_Roof": 1, WAREHOUSE+"_Roof_01": 16,
          WAREHOUSE+"_Roof_02": 8, WAREHOUSE+"_Roof_03": 4}


def special(slug, parts):
    if slug == "paramo" and Counter(p["name"] for p in parts) == PANELS:
        return "overview_roof"
    if slug == "erangel" and _hall(parts):
        return "warehouse"
    for group in (WITH_GROUP, COMPONENTS, COMPLEXES, REPAIRS):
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


def replacement(kind, parts, old, *, field, fallback, group=None):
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
    if kind in PLANNED:
        return PLANNED[kind].build(parts, old, field)
    if kind in WITH_GROUP:
        return WITH_GROUP[kind].build(parts, old, field, group=group)
    return fallback(parts)

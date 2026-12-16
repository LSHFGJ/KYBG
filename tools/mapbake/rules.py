"""Whitelist the map and family together. Never replace arbitrary neighbours."""
from collections import Counter

import adjacent_floors
import alpine_plates
import apartment_caps
import baltic_sheds
import base_utilities
import breakwater
import bungalow_roofs
import bungalow_wings
import canal_decks
import canal_spans
import cottage_roofs
import castle_spans
import channel_spans
import chapels
import city_cranes
import city_spans
import coastal_roofs
import coal_roofs
import coil_plates
import commercial_attics
import commercial_roofs
import construction_spans
import courtyard_plates
import courtyard_tops
import curve_spans
import dam_complex
import delta_spans
import desert_commercial
import desert_caps
import desert_halls
import desert_spans
import desert_storeys
import dock_complex
import dock_frames
import east_paths
import east_quay
import factory_caps
import farm_sheds
import field_tents
import forklift_spans
import frost_halls
import frost_lumber
import garden_spans
import gym_tops
import hangar_roofs
import harbor_cranes
import haven_caps
import industrial_halls
import joined_bungalows
import junction_spans
import jungle_spans
import karakin_forms
import lighthouse_quay
import long_spans
import lucerne_spans
import market_roofs
import mid_spans
import mill_plates
import mine_roofs
import minor_crossings
import north_spans
import outer_castle
import pitched
import plant_houses
import porch_floors
import port_slabs
import prison_sheds
import quarry_spans
import quay_cranes
import residential_rows
import river_spans
import ruin_caps
import rural_houses
import sales_plates
import school_roofs
import shack_lintels
import shelf_halls
import ship_parts
import ship_platforms
import shipyard_plates
import shipyard_quay
import shipyard_roofs
import short_spans
import silo_caps
import snow_residences
import snow_spans
import solar_landings
import steel_plates
import storage_roofs
import tank_yards
import tenement_plates
import tent_roofs
import thatched_roofs
import tiger_frames
import tile_roofs
import town_caps
import town_spans
import training_roofs
import tunnel_caps
import urban_spans
import village_eaves
import village_spans
import volcano_halls
import warehouse_pads
import west_spans
import wide_spans
import winter_attics
import winter_glass
import winter_roads
import winter_storeys
import work_spans
import yard_frames

from bridges import STAIRS
from buildings import SMALL


COMPONENTS = {"desert_span": desert_spans, "jungle_span": jungle_spans,
              "gantry": yard_frames, "dock_crane": dock_frames}
REPAIRS = {"panel_roof": desert_halls, "greenhouse": plant_houses,
           "shelf_floor": shelf_halls, "tower_crane": city_cranes, "gable": pitched}
COMPLEXES = {
    "warehouse_pad": warehouse_pads, "tank_yard": tank_yards,
    "coastal_roof": coastal_roofs, "lumber_floor": frost_lumber,
    "city_row": commercial_roofs, "utility_roof": base_utilities,
    "bank_span": canal_decks, "beam_floor": haven_caps, "palace_wing": courtyard_tops,
    "tunnel_cap": tunnel_caps, "village_eaves": village_eaves,
    "quarry_span": quarry_spans, "sales_floor": sales_plates, "gym_roof": gym_tops,
    "solar_floor": solar_landings, "commercial_floor": desert_commercial,
    "coil_plate": coil_plates, "ship_platform": ship_platforms, "mine_roof": mine_roofs,
    "harbour": dock_complex, "seawall": karakin_forms, "dam": dam_complex, "shed": desert_caps,
    "shared_slab": volcano_halls, "port": port_slabs, "quay": shipyard_quay,
    "river_span": river_spans, "snow_span": snow_spans, "long_span": long_spans,
    "minor_span": minor_crossings, "castle_span": castle_spans, "east_quay": east_quay,
    "mid_span": mid_spans, "short_span": short_spans,
    "west_span": west_spans, "village_span": village_spans, "outer_span": outer_castle,
    "north_span": north_spans, "forklift_span": forklift_spans, "coal_roof": coal_roofs,
    "work_span": work_spans, "construction_span": construction_spans,
    "wide_span": wide_spans, "causeway": lighthouse_quay, "field_tent": field_tents,
    "canal_span": canal_spans, "curve_span": curve_spans, "east_span": east_paths,
    "winter_span": winter_roads, "training_roof": training_roofs,
    "junction_span": junction_spans, "breakwater": breakwater,
    "quay_crane": quay_cranes, "palace_roof": tile_roofs,
    "prison": prison_sheds, "school_roof": school_roofs,
    "town_span": town_spans, "lucerne_span": lucerne_spans, "delta_span": delta_spans,
    "channel_span": channel_spans, "garden_span": garden_spans,
    "city_span": city_spans, "urban_span": urban_spans,
    "tiger_crane": tiger_frames, "harbor_crane": harbor_cranes, "apartment": apartment_caps,
    "farm_shed": farm_sheds, "silos": silo_caps, "glass_panels": winter_glass,
    "rural_house": rural_houses, "hangar": hangar_roofs, "tent": tent_roofs,
    "town_roof": town_caps, "market_roof": market_roofs,
    "mill_floor": mill_plates, "desert_floor": desert_storeys,
    "snow_hall": frost_halls, "porch": porch_floors, "shack": shack_lintels,
    "storage_roof": storage_roofs, "shipyard_floor": shipyard_plates,
    "bungalow": bungalow_roofs, "thatch": thatched_roofs, "cottage": cottage_roofs,
    "joined_thatch": joined_bungalows,
    "ruin_roof": ruin_caps, "adjacent_floor": adjacent_floors,
    "warehouse_floor": steel_plates, "courtyard_floor": courtyard_plates,
    "tenement_floor": tenement_plates,
}
# A single group cannot establish that the opposite slope exists.
PLANNED = {"bungalow_wing": bungalow_wings}
# These repairs must also account for doors, fixtures and adjacent details.
WITH_GROUP = {
    "chapel": chapels,
    "baltic_floor": baltic_sheds,
    "snow_floor": snow_residences,
    "commercial_attic": commercial_attics,
    "row_roof": residential_rows, "industrial_halls": industrial_halls,
    "factory": factory_caps, "ship_part": ship_parts,
    "alpine_floor": alpine_plates, "attic_floor": winter_attics, "winter_floor": winter_storeys,
}
SUPPORT = {"miramar": "desert_span", "sanhok": "jungle_span"}
WAREHOUSE = "SM_Chimera_Local_Warehouse_01"
PANELS = {WAREHOUSE: 1, WAREHOUSE+"_Roof": 1, WAREHOUSE+"_Roof_01": 16,
          WAREHOUSE+"_Roof_02": 8, WAREHOUSE+"_Roof_03": 4}


def _overview_group(slug, parts):
    if slug == "erangel":
        return chapels.dome(parts)
    return slug == "paramo" and Counter(p["name"] for p in parts) == PANELS


def special(slug, parts):
    if _overview_group(slug, parts):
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


def _complex(kind, parts, old, *, field, existing):
    build = COMPLEXES[kind].build
    if kind == "ship_platform":
        lower = build(parts, old, field)
        return (shipyard_roofs.build(parts, lower, field) or lower) if lower else None
    if kind == "palace_roof":
        return build(parts, old, field, existing=existing)
    if kind in ("minor_span", "curve_span", "urban_span"):
        return build(parts, old, field, existing=(existing or {}).get("deck_0"))
    return build(parts, old, field)


def _overview_detail(parts, old):
    if chapels.dome(parts):
        return old if old.keys() == {"wall_0", "slab_0"} else None
    return old if any(k.startswith("roof_") for k in old) else None


def replacement(kind, parts, old, *, field, fallback, group=None, existing=None):
    if kind == "overview_roof":
        return _overview_detail(parts, old)
    if kind in ("desert_span", "jungle_span"):
        return COMPONENTS[kind].build(parts, field=field)
    if kind in COMPONENTS:
        return COMPONENTS[kind].build(parts)
    if kind in REPAIRS:
        return REPAIRS[kind].build(parts, old)
    if kind in COMPLEXES:
        return _complex(kind, parts, old, field=field, existing=existing)
    if kind in PLANNED:
        return PLANNED[kind].build(parts, old, field)
    if kind in WITH_GROUP:
        return WITH_GROUP[kind].build(parts, old, field, group=group)
    return fallback(parts)

"""Keep coastal houses' upper plates and caps off their ground-level piers."""
import numpy as np
from shapely import contains_xy, get_parts, polygons, union_all
from shapely.geometry import Polygon

from forms import prism

# Local elevations of the two wall sections and the roof crest.
PROFILES = {
    "Kiki_Coastal_01": (5., 8.5, 12.83),
    "Kiki_Coastal_02": (5.5, 9.85, 13.82),
    "Kiki_Coastal_03": (4.7, 7.7, 11.89),
}
ATTACHMENTS = {"Kiki_BC_Rural_01_ConcretePatio", "Kiki_Bathroom_Shower_01",
               "Kiki_Coastal_Debris_Roof_03", "SM_Lion_Dock_Walkway_03"}
GRID = .005
EAVE = .10
WALL_MARGIN = .15
MAX_CUT_SHIFT = .40
MIN_SPILL_AREA = 8.
PIER_WIDTH = (1.6, 2.6)
PIER_LENGTH = (5., 15.)
SURFACE_STEP = .3
SAME_LEVEL = .6
STOREY_GAP = 2.5
MIN_LOW_FRACTION = .55
MAX_LEVEL_FRACTION = .20
MIN_RETAINED = .75
HEIGHT_TOLERANCE = .04
ROOF_THICKNESS = .32
SLAB_THICKNESS = .22


def matches(slug, parts):
    if slug != "deston":
        return False
    houses = [p for p in parts if p["name"] in PROFILES]
    if len(houses) != 1:
        return False
    house, = houses
    allowed = ATTACHMENTS | {house["name"], house["name"] + "_Garage"}
    return all(p["name"] in allowed for p in parts)


def _profile(house, parts):
    base = house["origin_height_m"]
    cuts = [s["height_m"] for s in house["sections"]]
    if len(cuts) != 2:
        return None
    levels = np.array([*cuts, house["vertical_bounds_m"][1]])
    if not np.allclose(levels - base, PROFILES[house["name"]], atol=HEIGHT_TOLERANCE, rtol=0):
        return None
    if any(p["vertical_bounds_m"][1] >= cuts[1] for p in parts if p is not house):
        return None
    return levels


def _roof_outline(house):
    # Keep the existing openings. Tiny holes in the reference projection
    # alone cannot establish new openings in a floor below it.
    pieces = [Polygon(r).buffer(0) for facet in house["roof_facets"]
              for r in facet["outlines"] if len(r) >= 4]
    shape = union_all(pieces, grid_size=GRID)
    outer = [Polygon(p.exterior) for p in get_parts(shape) if p.geom_type == "Polygon"]
    return union_all(outer).buffer(EAVE, join_style="mitre").simplify(HEIGHT_TOLERANCE)


def _protected(layers, first_cut, mask):
    support = mask.buffer(WALL_MARGIN)
    for name, faces in layers.items():
        if not name.startswith(("wall_", "balcony_", "stair_", "deck_")):
            continue
        points = faces.reshape(-1, 3)
        upper = points[points[:, 1] > first_cut + MAX_CUT_SHIFT]
        if len(upper) and not contains_xy(support, upper[:, 0], upper[:, 2]).all():
            return False
    return True


def _plan(faces, height):
    rows = np.abs(faces[:, :, 1] - height).max(axis=1) < GRID
    top = faces[rows, :, ::2]
    return union_all(polygons(top), grid_size=GRID)


def _unsupported(piece, field, height):
    # Sample inside each narrow extension separately. The surface is a
    # coarse grid, so require an area of low readings, not one isolated hit.
    if piece.area < MIN_SPILL_AREA:
        return False
    box = np.asarray(piece.minimum_rotated_rectangle.exterior.coords)
    edges = np.linalg.norm(np.diff(box, axis=0), axis=1)
    if not PIER_WIDTH[0] <= edges.min() <= PIER_WIDTH[1]:
        return False
    if not PIER_LENGTH[0] <= edges.max() <= PIER_LENGTH[1]:
        return False
    west, north, east, south = piece.bounds
    x, z = np.mgrid[west:east:SURFACE_STEP, north:south:SURFACE_STEP]
    inside = contains_xy(piece, x, z)
    if not inside.any():
        return False
    levels = field.sample(x[inside], z[inside], raw=True)
    return (np.isfinite(levels).all()
            and np.mean(levels >= height - SAME_LEVEL) < MAX_LEVEL_FRACTION
            and np.mean(levels < height - STOREY_GAP) >= MIN_LOW_FRACTION)


def _trim(faces, mask, *, expected, thickness, field):
    y = faces[:, :, 1]
    low, high = float(y.min()), float(y.max())
    if abs(high - expected) > MAX_CUT_SHIFT or abs(high - low - thickness) > HEIGHT_TOLERANCE:
        return None
    if np.any(np.minimum(high - y, y - low) > GRID):
        return None
    plan = _plan(faces, high)
    bottom = _plan(faces, low)
    if not bottom.is_empty and not plan.equals(bottom):
        return None
    spill = get_parts(plan.difference(mask))
    discard = [p for p in spill if _unsupported(p, field, high)]
    if not discard:
        return faces
    clipped = plan.difference(union_all(discard), grid_size=GRID)
    if clipped.area < plan.area * MIN_RETAINED:
        return None
    return _rebuild_plate(clipped, bottom, low=low, high=high)


def _rebuild_plate(clipped, bottom, *, low, high):
    fresh = prism(clipped, bottom=low, top=high)
    # The original cap has a top and fascia but no internal ceiling.
    if bottom.is_empty:
        fresh = fresh[fresh[:, :, 1].max(axis=1) > low + GRID]
    if not len(fresh) or not _plan(fresh, high).equals(clipped):
        return None
    if not bottom.is_empty and not _plan(fresh, low).equals(clipped):
        return None
    return fresh


def _upper_plate(old, cut):
    plates = [k for k, f in old.items() if k.startswith("slab_")
              and len(f) and abs(float(f[:, :, 1].max()) - cut) <= MAX_CUT_SHIFT]
    return plates[0] if len(plates) == 1 else None


def _select_layers(house, parts, old):
    profile = _profile(house, parts)
    caps = [k for k in old if k.startswith("roof_")]
    if profile is None or len(caps) != 1:
        return None
    lower, upper, peak = profile
    mask = _roof_outline(house)
    if mask.is_empty or not _protected(old, lower, mask):
        return None
    cap, = caps
    slab = _upper_plate(old, upper)
    if slab is None or not len(old[cap]):
        return None
    return mask, cap, slab, upper, peak


def build(parts, old, field):
    if field is None or not matches("deston", parts):
        return None
    house = next(p for p in parts if p["name"] in PROFILES)
    selected = _select_layers(house, parts, old)
    if selected is None:
        return None
    mask, cap, slab, upper, peak = selected
    roof = _trim(old[cap], mask, expected=peak, thickness=ROOF_THICKNESS, field=field)
    if roof is None or roof is old[cap]:
        return None
    floor = _trim(old[slab], mask, expected=upper, thickness=SLAB_THICKNESS, field=field)
    if floor is None:
        return None
    return {**old, cap: roof, slab: floor}

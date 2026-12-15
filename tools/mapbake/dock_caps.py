"""Evidence-only hints for Sanhok dock-roof coverage findings.

Call coverage_hint with a normalized placement and nearby normalized placements.
The caller supplies all relevant placements, including those in adjacent tiles.
A hint is not evidence that a surface or support is missing or damaged.
"""
from engine.normalize import instance_record
from shapely.geometry import Polygon
from shapely.ops import unary_union

DOCK = 'BM_DES_Dock_Roof'
ROOFS = frozenset(('SM_DES_Bootcamp_Warehouse_Roof_Modul_01',
                   'SM_DES_Bootcamp_Warehouse_Roof_Modul_02'))
BEAM = 'SM_DES_FloorMetalBeam_400_01'
NEAR_M = 1.0
MAX_BEAM_GAP_M = 8.0


def _footprint(part):
    polygons = [Polygon(ring) for ring in part.get('outlines', []) if len(ring) >= 3]
    if not polygons or any(not p.is_valid or p.area <= 0 for p in polygons):
        return None
    return unary_union(polygons)


def _relation(target, other, footprint):
    name = other.get('name')
    if name not in ROOFS and name != BEAM:
        return None
    shape = _footprint(other)
    if shape is None or shape.distance(footprint) > NEAR_M:
        return None
    low, high = target['vertical_bounds_m']
    bottom, top = other['vertical_bounds_m']
    if name in ROOFS:
        if high < bottom or low > top:
            return None
        area = shape.intersection(footprint).area
        return ('roof', shape.distance(footprint), other['key'], area, bottom, top)
    gap = low - top
    if gap < 0 or gap > MAX_BEAM_GAP_M:
        return None
    return ('beam', shape.distance(footprint), other['key'], gap, bottom, top)


def _describe(relation):
    kind, distance, key, value, bottom, top = relation
    if kind == 'roof':
        return (f'Roof module {key} has a projection overlap of {value:.2f} m², '
                f'distance {distance:.2f} m, height range {bottom:.2f}–{top:.2f} m')
    return (f'Beam {key} has a projection distance of {distance:.2f} m, '
            f'top {value:.2f} m below dock panel')


def coverage_hint(slug, part, neighbours):
    """Return an English review hint, or None when no relevant evidence exists."""
    if slug != 'sanhok' or part.get('name') != DOCK:
        return None
    try:
        footprint = _footprint(part)
        if footprint is None:
            return None
        relations = [_relation(part, item, footprint) for item in neighbours]
        relations = sorted((r for r in relations if r is not None), key=lambda r: (r[0], r[1], r[2]))
        roofs = [r for r in relations if r[0] == 'roof'][:2]
        beams = [r for r in relations if r[0] == 'beam'][:2]
        if not roofs and not beams:
            return None
        detail = '. '.join(_describe(r) for r in roofs + beams)
        return (detail + '. Projected bounds only. Contact, missing support and original damage '
                'are unconfirmed. Check the actual geometry and neighbouring tiles.')
    except (KeyError, TypeError, ValueError):
        return None


def annotate(snapshot, leads):
    targets = {r['uid']: r for r in leads if r['model'] == DOCK}
    if not targets or snapshot.slug != 'sanhok':
        return
    # Placement ownership can differ from the tile containing the footprint.
    wanted = ROOFS | {BEAM}
    parts = {}
    for job in snapshot.jobs.values():
        for uid, row in job.get('instances', ()):
            model = snapshot.models[row[0]]
            if uid in targets or model['name'] in wanted:
                parts[uid] = instance_record(row, model, key=uid)
    for uid, row in targets.items():
        hint = coverage_hint(snapshot.slug, parts[uid], parts.values())
        if hint:
            row['reason'] += ' ' + hint

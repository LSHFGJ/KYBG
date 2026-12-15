"""Record unsupported sheet proposals without treating them as confirmed defects."""
from collections import defaultdict

import numpy as np

import large_eaves
import medium_wings
from mesh_io import read_mesh
from neighbours import Neighbours
from survey import EMPTY


def _eaves(snapshot, parts, layers):
    evidence = large_eaves.audit(snapshot, parts, layers)
    if not evidence or not evidence["reasons"]:
        return None
    reasons = ", ".join(s.replace("_", " ") for s in evidence["reasons"])
    x, z, _ = evidence["roof_anchor_m"]
    area = round(evidence["patch_area_m2"], 1)
    note = f"Proposed sheet area {area:g} m². Skipped due to {reasons}."
    if pillars := evidence["source_pillars"]:
        distance = pillars[0]["reference_distance_m"]
        note += f" Nearest placed pillar is {distance:.1f} m from the {evidence['distance_reference'].replace('_', ' ')}."
    return dict(uid=evidence["uid"], model=parts[0]["name"], kind="roof support",
                x=round(x, 1), z=round(z, 1), reason=note, area_m2=area)


def _checks(snapshot):
    groups = defaultdict(list)
    for module in (medium_wings, large_eaves):
        for key, parts in module.collect(snapshot):
            groups[key].append((module, parts))
    return groups


def inspect_supports(snapshot, folder):
    """Use final surfaces in all overlapping cells, including additions by later owners."""
    if snapshot.slug != "sanhok":
        return []
    groups = _checks(snapshot)
    if not groups:
        return []
    cells = Neighbours(snapshot, folder)
    notes = []
    for key, checks in sorted(groups.items()):
        layers = read_mesh(cells.blob(key))
        nearby = cells.around(key, [part for _, parts in checks for part in parts])
        for name, faces in nearby.items():
            layers[name] = np.concatenate([layers.get(name, EMPTY), faces])
        for module, parts in checks:
            if module is large_eaves:
                note = _eaves(snapshot, parts, layers)
            else:
                note = module.review_skip(key, parts, layers, field=snapshot.field)
            if note:
                notes.append(dict(note, status="context", tile=key))
    return notes

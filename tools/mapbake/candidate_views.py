"""Give outstanding survey findings their own local, labelled camera views."""
from collections import defaultdict
from math import ceil, hypot, isfinite

from compare import Site


def _dimensions(lead, row, snapshot):
    extents = []
    levels = list(lead.get("levels_m", ())) or list(lead.get("plates_m", ()))
    if row and not levels:
        a, b, c, d, _, _, up = row[1:8]
        west, north, low, east, south, high = snapshot.models[row[0]]["bbox"]
        levels = [up+low, up+high]
        extents.extend((hypot(a, b)*(east-west), hypot(c, d)*(south-north)))
    if not levels:
        levels = [snapshot.field.sample(lead["x"], lead["z"])]
    profile = lead.get("profile")
    if profile:
        extents += [profile["step"]*profile[axis] for axis in ("width", "height")]
    extents.append(lead.get("area_m2", 0.)**.5)
    span = max(extents)
    bottom, top = min(levels), max(levels)
    width = max(44., span*1.65, (top-bottom)*2.1)
    return round((top+bottom)*.5), min(200, ceil(width))


def _site(lead, row, snapshot):
    x, z = round(lead["x"]), round(lead["z"])
    y, width = _dimensions(lead, row, snapshot)
    radius = ceil(width*.7)
    kind = lead["kind"]
    title = f"{snapshot.slug.title()} · Review · {kind.title()} · {x}, {z}"
    return Site(title, (x, y, z), width, -30, 30, (radius, radius),
                owner=lead["tile"], section=kind == "floor coverage")


def _per_tile(snapshot, rows):
    pending = defaultdict(list)
    for lead in rows:
        if lead["status"] != "review" or lead.get("comparison"):
            continue
        if lead["tile"] not in snapshot.jobs:
            continue
        if all(lead.get(axis) is not None and isfinite(lead[axis]) for axis in ("x", "z")):
            pending[lead["tile"]].append(lead)
    return pending


def link_views(snapshot, rows, *, page_size):
    """Keep repair links intact and never promote an observation to revised."""
    pages = {}
    for tile, leads in _per_tile(snapshot, rows).items():
        instances = dict(snapshot.jobs[tile].get("instances", ()))
        views = {}
        for lead in leads:
            site = _site(lead, instances.get(lead["uid"]), snapshot)
            if site not in views:
                name = f"review_{tile}_{len(views)//page_size}/compare.html"
                group = pages.setdefault(name, [])
                views[site] = f"{snapshot.slug}/{name}#{len(group)}"
                group.append(site)
            lead["comparison"] = views[site]
    return pages

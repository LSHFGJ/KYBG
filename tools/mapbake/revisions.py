"""Geometry summaries shared by detail repairs and the offline comparison pages."""
import numpy as np

EMPTY = np.empty((0, 3, 3), dtype="<f4")


def summarize(layers):
    decks = layers.get("deck_0", EMPTY).astype(float)
    # Top-facing deck area only. Vertical fascia and bottom faces do not count.
    a, b, c = decks.transpose(1, 0, 2)
    area = np.maximum(0, np.cross(b-a, c-a)[:, 1]).sum() / 2
    return dict(deck_area_m2=round(float(area), 1),
                slabs=sorted(int(k.split("_")[1]) for k in layers if k.startswith("slab_")),
                top_m=round(max((float(v[:, :, 1].max()) for v in layers.values() if len(v)), default=0), 2))


def report(kind, parts, old, *, fresh):
    vertices = np.concatenate(list(fresh.values())).reshape(-1, 3)
    if not np.isfinite(vertices).all():
        raise ValueError(f"non-finite replacement: {kind}")
    low, high = vertices.min(axis=0), vertices.max(axis=0)
    point = (low + high) / 2
    return dict(kind=kind, uid=min(p["key"] for p in parts),
                center_m=[round(float(point[i]), 1) for i in (0, 2)],
                bounds_m=np.round(np.r_[low, high].astype(float), 2).tolist(),
                models=sorted({p["name"] for p in parts}),
                before=summarize(old), after=summarize(fresh))

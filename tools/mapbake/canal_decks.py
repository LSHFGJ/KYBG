"""Recover the surveyed Rondo crossing with one steep bank."""
import numpy as np

import channel_spans as spans
from forms import Mesh

FRAME = np.array([.895, -.447, .447, .895, 5443.8, 5022.34])
END = 18.
BLEND_START = 14.
CLEARANCE = .065
MAX_TERRAIN_EXCESS = .1


def matches(slug, parts):
    if slug != 'rondo' or not parts:
        return False
    try:
        fitted = spans._layout(parts)
        if fitted is None or fitted[0].body != spans.L01 or fitted[0].end != spans.L04:
            return False
        return any(p['name'] == spans.L01 and
                   np.allclose(p['transform'], FRAME, atol=.005, rtol=0) for p in parts)
    except (KeyError, TypeError, ValueError):
        return False


def _steep_bank(profile, field):
    stations = np.arange(END + 1.)
    ground, _ = spans._terrain(profile, field, -stations)
    if not np.isfinite(ground).all():
        return None
    bank = ground[-1]
    if np.max(abs(bank - profile.deck)) > .2:
        return None
    blend = np.clip((stations-BLEND_START)/(END-BLEND_START), 0., 1.)[:, None]
    levels = profile.deck + blend * (bank-profile.deck)
    levels[:-1] = np.maximum(levels[:-1], ground[:-1] + CLEARANCE)
    levels[-1] = bank
    if (np.max(ground-levels) > MAX_TERRAIN_EXCESS or
            np.max(abs(np.diff(levels, axis=0))) > spans.MAX_SLOPE):
        return None
    # Require actual ground contact beyond the end, not a floating cut-off.
    beyond, _ = spans._terrain(profile, field, np.array([-END-1.]))
    if not np.isfinite(beyond).all() or np.min(beyond[0]-bank) < 0.:
        return None
    return list(zip(-stations, levels))


def _has_deck(old):
    return any(k.startswith('deck') and np.asarray(v).size for k, v in old.items())


def _site_profile(parts):
    anchor = next(p for p in parts if p['name'] == spans.L01 and
                  np.allclose(p['transform'], FRAME, atol=.005, rtol=0))
    layout, frame = spans._layout([anchor, *[p for p in parts if p is not anchor]])
    return layout, spans._profile(parts, layout, frame)


def _geometry(profile, sections, *, field, layout):
    side = [profile.axis[1], -profile.axis[0]]
    mesh = Mesh({'transform': [*side, *profile.axis, *profile.origin],
                 'origin_height_m': 0.})
    spans._panels(mesh, profile, sections)
    if not spans._supports(mesh, profile, field, layout=layout):
        return None
    return {layer: mesh.faces(layer) for layer in mesh.layers}


def build(parts, old, field):
    if not matches('rondo', parts) or not old or field is None:
        return None
    try:
        if _has_deck(old):
            return None
        layout, profile = _site_profile(parts)
        if profile is None:
            return None
        left = _steep_bank(profile, field)
        right = spans._approach(profile, field, 1, centre=profile.deck)
        if left is None or right is None:
            return None
        return _geometry(profile, [*left[:0:-1], *right], field=field, layout=layout)
    except (KeyError, TypeError, ValueError, OverflowError, StopIteration):
        return None

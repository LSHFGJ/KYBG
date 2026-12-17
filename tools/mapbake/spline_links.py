"""Join the two transverse paths to the surveyed northern snow bridge."""
import numpy as np
from shapely.geometry import Polygon, box

from forms import Mesh, prism
from short_spans import EDGE, END, THICKNESS, SITES, matches

# The original spline used the median object height under each panel.
# Only four panels overlap the raised bridge footprint at this crossing.
CHANNEL = box(-EDGE, -END, EDGE, END)


def side_panels(mesh, outline, banks):
    """Keep both original banks outside the channel, sharing the edge slope."""
    sides = outline.difference(CHANNEL)
    local = prism(sides, bottom=-THICKNESS, top=0.).astype(float)
    for edge, index in ((-EDGE, 0), (EDGE, 2)):
        mask = local[:, :, 0]*edge > 0
        level = np.interp(local[:, :, 2][mask], [-END, END],
                          [banks[0][index], banks[1][index]])
        local[:, :, 1][mask] += level-mesh.origin[1]
    return mesh.world(local).astype('<f4')


def _transverse(rings, mesh):
    inverse = np.linalg.inv(mesh.basis[::2, ::2])
    keep, join = [], []
    for ring in rings:
        local = (np.asarray(ring)-mesh.origin[::2]) @ inverse
        outline = Polygon(local)
        if outline.intersects(CHANNEL) and outline.intersection(CHANNEL).area > 0:
            join.append(outline)
        else:
            keep.append(ring)
    if len(join) != 4 or not all(_known_shape(shape) for shape in join):
        raise ValueError('unexpected transverse paths at the northern snow bridge')
    return keep, join


def _known_shape(shape):
    west, north, east, south = shape.bounds
    return (-6. < west < east < 12. and 4.8 < south-north < 5.8
            and 4. < abs((north+south)/2) < 9. and shape.is_valid)


def _replace(rings, part, layers, *, changes):
    mesh = Mesh(part)
    remaining, join = _transverse(rings, mesh)
    # Take the heights from the replacement itself. The raw grid at the
    # crossing also sees the raised outer structure, above the actual deck.
    deck = layers['deck_0']
    banks = []
    for end in (-END, END):
        points = mesh.world([(x, 0., end) for x in (-EDGE, 0., EDGE)])[:, ::2]
        near = np.linalg.norm(deck[:, :, None, ::2]-points, axis=3) < .01
        banks.append([deck[:, :, 1][mask].max() for mask in near.transpose(2, 0, 1)])
    sides = np.concatenate([side_panels(mesh, shape, banks) for shape in join])
    changes['deck_0'].append(sides)
    layers['deck_0'] = np.concatenate([deck, sides])
    return remaining


def adjusted_decks(rings, context, edits):
    """Remove exactly the matched source rings from both regeneration passes."""
    _, notes, changes, horizons = edits
    for index, note in enumerate(notes):
        if note['kind'] != 'short_span' or not rings:
            continue
        uid, layers = horizons[index]
        parts = next(group['parts'] for group in context[0] if group['id'] == uid)
        if matches('vikendi', parts) and np.allclose(
                parts[0]['transform'], SITES[0], rtol=0, atol=.025):
            return _replace(rings, parts[0], layers, changes=changes)
    return rings

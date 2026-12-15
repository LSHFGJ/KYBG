"""The lower surveyed road must remain open between the original footing sides."""
from types import SimpleNamespace
import unittest

import numpy as np
from shapely.geometry import Polygon

import minor_crossings as lower
import pier_passages as piers
from survey import heights


def west_pier():
    anchor = np.array([1645.30, 3772.28])
    axes = np.array([[-.8128, .5826], [-.5826, -.8128]])
    corners = np.array([[-3.17, -17.36], [5.33, -17.36], [5.33, 17.36], [-3.17, 17.36]])
    return dict(name=piers.NAME, key="pier", origin_height_m=29.5, transform=[*axes.ravel(), *anchor],
                local_bounds_m=piers.BOUNDS, outlines=[corners @ axes + anchor])


class ThroughPierTest(unittest.TestCase):
    def test_pier_opens_only_through_the_lower_deck(self):
        part = west_pier()
        faces = piers.opening(part)
        a, b, c = faces.transpose(1, 0, 2)
        self.assertTrue((np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0).all())
        origin = np.array(part["transform"][4:])
        # Look parallel to the lower road, then across the protected outer walls.
        along = np.asarray(lower.ROTATED_AXIS)
        across = np.asarray(lower.ROTATED_SIDE)
        xz = faces[:, :, ::2] - origin
        rotated = np.stack((xz @ across, xz @ along, faces[:, :, 1]), axis=-1)
        points = np.array([[z, y] for z in (-3., 0., 3.) for y in (8.2, 10.3, 12.)])
        self.assertTrue(np.all(~np.isfinite(heights(rotated, points))))
        solid = np.array([[-7, 10.], [7, 10.], [0., 16.], [0., 6.]])
        self.assertTrue(np.all(np.isfinite(heights(rotated, solid))))
        self.assertAlmostEqual(22.39, float(faces[:, :, 1].max()), places=3)
        self.assertGreater(Polygon(part["outlines"][0]).area, 280.)

    def test_other_piers_and_changed_shapes_are_never_cut(self):
        part = west_pier()
        self.assertTrue(piers.crosses(part))
        for transform in [(-.8128, .5826, -.5826, -.8128, 1721.62, 3717.57),
                          (1., 0., 0., 1., 1645.3, 3772.28)]:
            self.assertFalse(piers.crosses(dict(part, transform=transform)))
        self.assertFalse(piers.crosses(dict(part, origin_height_m=24.5)))
        self.assertFalse(piers.crosses(dict(part, name="Sidewalk")))
        self.assertFalse(piers.plan(SimpleNamespace(slug="rondo")))

    def test_only_identified_block_nodes_are_replaced(self):
        target = dict(group="blocks", role="wall", audit={"source": "pier"})
        other = dict(group="blocks", role="wall", audit={"source": "another"})
        grouped = dict(group="house", role="wall", audit={"source": "pier"})
        keep, selected = piers.split([target, other, grouped], {"pier"})
        self.assertEqual([target], selected)
        self.assertEqual([other, grouped], keep)
        with self.assertRaisesRegex(ValueError, "pier"):
            piers.split([target, target], {"pier"})
        with self.assertRaisesRegex(ValueError, "pier"):
            piers.split([other, grouped], {"pier"})

"""Compare the atlas-wide surface scan to the original ray sampler."""
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

from highpoints import SurfaceIndex, SurfaceScan
from survey import heights


def field():
    return SimpleNamespace(origin=(-55., -16.), step=2., surface=np.zeros((6, 7)))


def quad(height):
    return np.array([[[-56, height, -16], [-48, height, -16], [-56, height, -8]],
                     [[-48, height, -16], [-48, height, -8], [-56, height, -8]]], dtype="<f4")


class SurfaceScanTests(unittest.TestCase):
    @patch("highpoints.BATCH_PIXELS", 13)
    def test_raster_matches_rays_at_dsm_cell_centres(self):
        f = field()
        rng = np.random.default_rng(7)
        triangles = rng.uniform((-58, -12, -20), (-34, 19, -1), (80, 3, 3)).astype("<f4")
        triangles[::9, 1] = triangles[::9, 2]
        triangles = np.concatenate([quad(4.), triangles, triangles[:, ::-1]])
        grid = SurfaceScan(f)
        grid.add({"roof_1": triangles})
        points = np.indices(f.surface.shape)[::-1].reshape(2, -1).T
        expected = heights(triangles, f.origin + (points + .5)*f.step)
        np.testing.assert_allclose(grid.roofs.ravel(), expected, atol=1e-5)

    def test_cross_tile_overhangs_keep_the_highest_surface_and_separate_decks(self):
        grid = SurfaceScan(field())
        grid.add({"roof_0": quad(8), "ground": quad(99), "rock_0": quad(77)})
        grid.add({"roof_3": quad(10), "wall_1": quad(9), "slab_4": quad(13)})
        grid.add({"deck_0": quad(3), "roof_-1": quad(-2)})
        self.assertEqual(10, grid.roofs[0, 0])
        decks = SurfaceIndex(grid.top.shape, grid.decks)
        _, levels = decks.query(([0], [0]))
        np.testing.assert_array_equal([3], levels)
        self.assertEqual(13, grid.top[0, 0])
        self.assertTrue(np.isneginf(grid.top[-1, -1]))

    def test_vertical_degenerate_and_off_map_triangles_have_no_coverage(self):
        grid = SurfaceScan(field())
        face = quad(8)
        face[:, :, 2] = -11
        grid.add({"deck_0": face, "wall_1": quad(4) + 45, "slab_0": quad(2) - 36})
        self.assertFalse(np.isfinite(grid.top).any())

    def test_separate_roofs_do_not_fill_a_gap(self):
        grid = SurfaceScan(field())
        grid.add({"roof_0": quad(3.) - (4, 0, 0)})
        grid.add({"roof_0": quad(2.) + (10, 0, 0)})
        self.assertEqual(3, grid.roofs[1, 0])
        self.assertEqual(2, grid.roofs[1, 5])
        self.assertTrue(np.isneginf(grid.roofs[1, 2]))
        self.assertTrue(np.isneginf(grid.roofs[1, 3]))

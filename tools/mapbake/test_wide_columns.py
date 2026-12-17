"""The approach piers must meet the deck from below on both mirrored ramps."""
import unittest

import numpy as np

import wide_columns as columns
from forms import Mesh
from test_wide_spans import Field, original, part, SITES
from wide_spans import build


def piers(index):
    result = []
    for i, (a, b, c, d, x, z, base) in enumerate(columns.SITES[index]):
        result.append(dict(name=columns.NAME, key=str(i), transform=[a, b, c, d, x, z],
                           origin_height_m=base, local_bounds_m=(-6.01, -1.04, 0, 6.01, 1.04, 14.54),
                           sections=[dict(height_m=base), dict(height_m=base+11)]))
    return result


def layer(index):
    site = SITES[index]
    return build([part(site)], original(site), Field(site))


class Columns(unittest.TestCase):
    def test_complete_columns_use_the_two_sections_and_meet_the_cap(self):
        for index in (0, 1):
            parts = piers(index)
            result = columns.fit(parts, layer(index)["deck_0"])
            self.assertEqual({"0", "1", "2"}, set(result))
            for p in parts:
                faces = result[p["key"]]
                self.assertAlmostEqual(32.07, faces[:, :, 1].max(), places=3)
                m = Mesh(p)
                local = ((faces-m.origin) @ np.linalg.inv(m.basis)).reshape(-1, 3)
                for y, radius in [(0., 1.73), (11., 4.13)]:
                    ring = local[np.abs(local[:, 1]-y) < .01]
                    self.assertAlmostEqual(radius, np.max(ring[:, 0]), places=3)
                a, b, c = faces.transpose(1, 0, 2)
                normals = np.cross(b-a, c-a)
                self.assertTrue((np.linalg.norm(normals, axis=1) > 0).all())
                self.assertTrue(np.all(normals[faces[:, :, 1].min(axis=1) > 32.06, 1] > 0))

    def test_neighbouring_supports_are_untouched(self):
        parts = piers(0)
        other = dict(parts[2], key="elsewhere", transform=[.611,-.222,.222,.611,4551.94,3467.73])
        updated = columns.fit([*parts, other], layer(0)["deck_0"])
        self.assertNotIn("elsewhere", updated)
        self.assertFalse(columns.for_spans(parts, [{"kind": "road"}], [(None, layer(0))]))

    def test_incomplete_wrong_height_and_unrelated_decks_are_rejected(self):
        parts = piers(1)
        with self.assertRaises(ValueError):
            columns.fit(parts[:-1], layer(1)["deck_0"])
        with self.assertRaises(ValueError):
            columns.fit(parts, layer(0)["deck_0"])
        parts[0]["sections"][1]["height_m"] -= 2
        with self.assertRaises(ValueError):
            columns.fit(parts, layer(1)["deck_0"])

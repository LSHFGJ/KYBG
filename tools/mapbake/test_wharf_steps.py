import unittest
from types import SimpleNamespace

import numpy as np

import wharf_steps


def rectangle(x0, z0, x1, *, z1, height):
    return np.array([[[x0, height, z0], [x1, height, z1], [x1, height, z0]],
                     [[x0, height, z0], [x0, height, z1], [x1, height, z1]]])


def node(x=6224.35, z=5943.66, height=-3.1):
    top = rectangle(x-.5, z-.2, x+.5, z1=z+.2, height=height)
    lower = rectangle(x-.5, z-2, x+.5, z1=z-1.6, height=height-3)
    faces = np.concatenate((top, lower))
    mesh = SimpleNamespace(positions=faces.reshape(-1, 3), indices=list(range(12)))
    return {'role': 'stair', 'audit': {'source': '24_23/b/78'}, 'mesh': mesh}


class WharfReviewTests(unittest.TestCase):
    def test_submerged_stair_source_contact_and_cover(self):
        stair = node()
        old = {'slab_2': rectangle(6223, 5942, 6226, z1=5945, height=-3.1)}
        proof = {'deck_0': rectangle(6223, 5942, 6226, z1=5945, height=-.1)}
        before = wharf_steps.inspect_stair(stair, old, sea_level=-2.2)
        after = wharf_steps.inspect_stair(stair, proof, sea_level=-2.2)
        self.assertEqual('24_23/b/78', before['source'])
        self.assertTrue(before['submerged'])
        self.assertAlmostEqual(0, before['contact_m'], places=3)
        self.assertEqual('slab_2', before['contact_layer'])
        self.assertIsNone(after['contact_m'])
        self.assertAlmostEqual(-.1, after['overhead_m'], places=3)
        self.assertEqual('deck_0', after['overhead_layer'])
        check = wharf_steps.compare(stair, old, proof, sea_level=-2.2)
        self.assertEqual(check["status"], "context")
        self.assertIn("below", check["reason"])
        self.assertEqual(check["uid"], '24_23/b/78')
        self.assertIsNone(wharf_steps.compare(stair, old, old, sea_level=-2.2))

    def test_report_only_new_disconnects_and_keep_the_comparison_link(self):
        stair = node(height=2)
        old = {"slab_0": rectangle(6223, 5942, 6226, z1=5945, height=2.)}
        after = {"deck_0": rectangle(6223, 5946, 6226, z1=5949, height=2.)}
        row = wharf_steps.compare(stair, old, after, sea_level=-2.2)
        self.assertEqual("review", row["status"])
        self.assertEqual("stair landing", row["kind"])
        self.assertAlmostEqual(2.14, row["distance_m"], places=2)
        self.assertIsNone(wharf_steps.compare(stair, after, old, sea_level=-2.2))
        link = "erangel/24_23_0/compare.html#1"
        reports = [dict(uid="first", kind="port", bounds_m=[0., 0., 0., 10., 10., 10.]),
                   dict(uid="second", kind="port", bounds_m=[6220., -10., 5940., 6229., 8., 5950.])]
        self.assertEqual("second", wharf_steps.owner(row, reports))
        self.assertEqual(link, wharf_steps.linked(row, "24_23", reports,
                         links={("24_23", "second"): link})["comparison"])

    def test_excludes_stairs_walls_small_and_low_faces(self):
        stair = node(x=0, z=0, height=2)
        layers = {'stair_0': rectangle(-3, -3, 3, z1=3, height=2),
                  'deck_0': np.concatenate((rectangle(-.1, -.1, .1, z1=.1, height=2),
                                            rectangle(3, -1, 5, z1=1, height=2),
                                            rectangle(-2, -2, 2, z1=2, height=1)))}
        result = wharf_steps.inspect_stair(stair, layers, sea_level=0)
        self.assertFalse(result['submerged'])
        self.assertAlmostEqual(2.5, result['contact_m'], places=3)
        self.assertIsNone(result['overhead_m'])

    def test_review_rejects_downward_and_narrow_contacts(self):
        stair = node(x=0, z=0, height=2)
        ceiling = rectangle(-2, -2, 2, z1=2, height=2)[:, ::-1, :]
        narrow = rectangle(-2, .3, 2, z1=.6, height=2)
        result = wharf_steps.inspect_stair(stair, {'deck_0': np.concatenate(
            (ceiling, narrow))}, sea_level=0)
        self.assertIsNone(result['contact_m'])

    def test_exterior_stair_above_sea_is_not_automatically_fixed(self):
        stair = node(x=2859.83, z=5753.08, height=-.985)
        stair['audit']['source'] = '11_22/b/309'
        result = wharf_steps.inspect_stair(stair, {}, sea_level=-2.2)
        self.assertFalse(result['submerged'])
        self.assertIsNone(result['contact_m'])
        self.assertIsNone(wharf_steps.compare(stair, {}, {}, sea_level=-2.2))

    def test_rejects_invalid_node_and_does_not_modify_layers(self):
        stair = node(x=0, z=0, height=2)
        layers = {'deck_0': rectangle(-2, -2, 2, z1=2, height=2)}
        before = layers['deck_0'].copy()
        self.assertIsNone(wharf_steps.inspect_stair({'role': 'wall'}, layers, sea_level=0))
        self.assertEqual("review", wharf_steps.compare(stair, layers, {}, sea_level=-2.2)["status"])
        np.testing.assert_array_equal(before, layers['deck_0'])


if __name__ == '__main__':
    unittest.main()

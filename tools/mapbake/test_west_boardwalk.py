import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
from shapely.geometry import Polygon
from engine.glb import Scene

import batch
from deck_joints import footprint
from forms import prism
from mesh_io import encode, read_mesh, replace_mesh
import west_boardwalk


ANCHOR = [[791.31, 4896.74], [789.87, 4902.46], [794.88, 4903.57],
          [796.32, 4897.84], [791.31, 4896.74]]
RING = [[788.29, 4907.81], [788.64, 4914.04], [788.59, 4914.18],
        [790.55, 4914.82], [792.53, 4909.33], [793.13, 4909.54],
        [794.88, 4903.57], [789.87, 4902.46], [788.29, 4907.81],
        [790.72, 4908.68], [788.29, 4907.81]]


class Field:
    def __init__(self, raw=.2, ground=-1.):
        self.raw, self.ground = raw, ground

    def sample(self, x, z, *, raw=False):
        return self.raw if raw else self.ground


def scene():
    faces = prism(Polygon(ANCHOR), bottom=-.18, top=.2)
    rings = [[], [], [], ANCHOR, RING]
    snapshot = SimpleNamespace(slug='vikendi', jobs={'3_19': {'decks': rings}},
                               field=Field(), detail=lambda key: {'deck_0': faces})
    return snapshot, {'City_3_19': faces.copy()}


def prepare(snapshot, far):
    with patch.object(west_boardwalk, 'read_mesh', side_effect=lambda value: value):
        return west_boardwalk.prepare(snapshot, far)


class BoardwalkTests(unittest.TestCase):
    def test_batch_sees_the_repaired_neighbour_and_updates_both_views_once(self):
        snapshot, updated = scene()
        key, city = '3_19', 'City_3_19'
        anchor = updated[city]
        model = Scene(extras={})
        source = encode(model.doc, model.binary)
        snapshot.detail = lambda _: self.fail("must use the latest tile")
        with TemporaryDirectory() as directory:
            tiles = Path(directory)
            path = tiles / (key + '.glb')
            path.write_bytes(replace_mesh(source, {'deck_0': anchor}))
            changes = {key: [{'uid': '3_19/deck/3'}]}
            for _ in range(2):
                batch._boardwalks(snapshot, tiles, changes, overview={}, updates=updated)
            after = read_mesh(path.read_bytes())['deck_0']
            np.testing.assert_array_equal(after[:len(anchor)], anchor)
            np.testing.assert_array_equal(updated[city], after)
            self.assertGreater(len(after), len(anchor))
            self.assertEqual([r['uid'] for r in changes[key]], ['3_19/deck/3', '3_19/deck/4'])

    def test_attaches_the_surveyed_polygon_and_leaves_the_spur_empty(self):
        snapshot, far = scene()
        key, index, faces = prepare(snapshot, far)[0]
        self.assertEqual(('3_19', 4), (key, index))
        self.assertAlmostEqual(49.36055, footprint(faces, .2).area, delta=.001)
        self.assertAlmostEqual(-.18, float(faces[:, :, 1].min()), places=5)
        self.assertEqual(11, len(snapshot.jobs['3_19']['decks'][4]))
        self.assertAlmostEqual(0, footprint(faces, .2).intersection(
            footprint(far['City_3_19'], .2)).area, places=4)

    def test_requires_both_views_and_refuses_existing_surfaces(self):
        snapshot, far = scene()
        self.assertEqual([], prepare(snapshot, {}))
        self.assertEqual([], prepare(snapshot, {'City_3_19': np.empty((0, 3, 3))}))
        snapshot.detail = lambda key: {'deck_0': np.empty((0, 3, 3))}
        self.assertEqual([], prepare(snapshot, far))
        snapshot, far = scene()
        filled = prism(Polygon(RING[:9]), bottom=-.18, top=.2)
        far['City_3_19'] = np.concatenate([far['City_3_19'], filled])
        self.assertEqual([], prepare(snapshot, far))
        graded = filled.copy()
        graded[:, :, 1] += (graded[:, :, 2]-4902.) * .08
        far['City_3_19'] = np.concatenate([far['City_3_19'][:-len(filled)], graded])
        self.assertEqual([], prepare(snapshot, far))
        snapshot, far = scene()
        original = snapshot.detail('3_19')['deck_0']
        snapshot.detail = lambda key: {'deck_0': np.concatenate([original, filled])}
        self.assertEqual([], prepare(snapshot, far))

    def test_requires_raw_support_empty_source_and_exact_site(self):
        snapshot, far = scene()
        snapshot.field.raw = 2.
        self.assertEqual([], prepare(snapshot, far))
        snapshot, far = scene()
        snapshot.field.ground = -3.
        self.assertEqual([], prepare(snapshot, far))
        snapshot, far = scene()
        snapshot.jobs['3_19']['decks'][4] = [[x + .1, z] for x, z in RING]
        self.assertEqual([], prepare(snapshot, far))
        snapshot, far = scene()
        snapshot.jobs['3_19']['decks'][3] = [[x + 1, z] for x, z in ANCHOR]
        self.assertEqual([], prepare(snapshot, far))
        snapshot, far = scene()
        snapshot.slug = 'elsewhere'
        self.assertEqual([], prepare(snapshot, far))


if __name__ == '__main__':
    unittest.main()

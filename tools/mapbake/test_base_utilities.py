import copy
import json
from pathlib import Path
import unittest

import numpy as np
from shapely.affinity import affine_transform
from shapely.geometry import LineString, Polygon
from shapely.ops import unary_union
from tiled_pipeline.model_blocks import read_slice

import base_utilities as utilities
from mesh_io import read_mesh
from projections import projection
from survey import heights
from test_industrial_halls import sample


ROOT = Path('target/atlas-input/erangel')
GLB = Path('target/atlas-glb/erangel/tiles/18_25.glb')


def source_roof(part):
    data = json.loads((ROOT / 'prepass.json').read_bytes())['data']
    model = {}
    for span in data['models']['blocks'].values():
        model.update({k: v for k, v in read_slice(ROOT / 'models.pack', span).items()
                      if k == part['model']})
    shape = projection(model[part['model']]).shape
    a, b, c, d, x, z = part['transform']
    return affine_transform(shape, [a, c, b, d, x, z])


@unittest.skipUnless(ROOT.exists() and GLB.exists(), 'offline data missing')
class BaseUtilitiesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.group, cls.old, cls.field = sample('18_25', 91)
        cls.parts = cls.group['parts']
        cls.result = utilities.build(cls.parts, cls.old, cls.field)

    def test_lightweight_matching_and_counterexamples(self):
        parts = [{k: p[k] for k in ('name', 'transform')} for p in self.parts]
        self.assertTrue(utilities.matches('erangel', parts))
        self.assertFalse(utilities.matches('miramar', parts))
        self.assertFalse(utilities.matches('erangel', parts[:-1]))
        altered = copy.deepcopy(parts)
        altered[0]['transform'][4] += .1
        self.assertFalse(utilities.matches('erangel', altered))
        other, _, _ = sample('23_23', 1376)
        self.assertFalse(utilities.matches('erangel', other['parts']))
        altered = copy.deepcopy(parts)
        aligned = next(p for p in altered if p['name'] == utilities.ALIGNED[0])
        aligned['transform'][5] += .2
        self.assertFalse(utilities.matches('erangel', altered))

    def test_real_roof_and_preserved_layers(self):
        self.assertIsNotNone(self.result)
        points = np.array([[4665, 6415], [4690, 6435], [4677.1, 6417.2]])
        current = read_mesh(GLB.read_bytes())
        self.assertTrue(np.allclose(25.56, heights(current['roof_9'], points), atol=.02))
        roofs = np.concatenate([v for k, v in self.result.items() if k.startswith('roof_')])
        self.assertTrue(np.allclose(11.41, heights(roofs, points), atol=.02))
        for key, value in self.old.items():
            if key not in ('roof_2', 'roof_9'):
                np.testing.assert_array_equal(value, self.result[key])
        self.assertEqual(6, len(self.group['doors']))
        for point in points[:2]:
            self.assertAlmostEqual(11.41, self.field.sample(*point, raw=True), delta=.05)

    def test_rejects_changed_geometry(self):
        old = dict(self.old, roof_9=self.old['roof_9'][:-1])
        self.assertIsNone(utilities.build(self.parts, old, self.field))
        parts = copy.deepcopy(self.parts)
        main = next(p for p in parts if p['name'] == utilities.MAIN)
        main['vertical_bounds_m'][1] += 1
        self.assertIsNone(utilities.build(parts, self.old, self.field))
        main['vertical_bounds_m'][1] -= 1
        main['local_bounds_m'][0] += 1
        self.assertIsNone(utilities.build(parts, self.old, self.field))
        parts = copy.deepcopy(self.parts)
        crane = next(p for p in parts if p['name'] == 'SM_Baltic_Gantry_Crane01_04')
        crane['outlines'] = [[(x + 1, z) for x, z in ring] for ring in crane['outlines']]
        self.assertIsNone(utilities.build(parts, self.old, self.field))

    def test_changed_room_geometry_is_rejected(self):
        parts = copy.deepcopy(self.parts)
        room = next(p for p in parts if p['name'] == 'Baltic_Military_UtilitiesRoom_02')
        for facet in room['roof_facets']:
            facet['outlines'] = [[(x + 1, z) for x, z in ring] for ring in facet['outlines']]
        self.assertIsNone(utilities.build(parts, self.old, self.field))

    def test_rejects_a_preexisting_room_roof(self):
        faces = self.result['roof_2']
        room = faces[np.all(np.isclose(faces[:, :, 1], 11.27, atol=.005), axis=1)]
        self.assertGreater(len(room), 0)
        old = dict(self.old, roof_2=room[:1])
        self.assertIsNone(utilities.build(self.parts, old, self.field))

    def test_high_roof_is_limited_to_crane_source(self):
        def upper(faces):
            return unary_union([Polygon(t[:, (0, 2)]) for t in faces
                                if np.allclose(t[:, 1], 25.56, atol=.005)])
        expected = utilities._crane_projection(self.parts)
        actual = upper(self.result['roof_9'])
        self.assertLess(expected.symmetric_difference(actual).area, .05)
        for face in self.result['roof_9']:
            if np.ptp(face[:, 1]) < .001:
                continue
            points = face[:, (0, 2)]
            distances = np.linalg.norm(points[:, None] - points[None, :], axis=2)
            i, j = np.unravel_index(np.argmax(distances), distances.shape)
            self.assertLess(LineString([points[i], points[j]]).difference(expected.buffer(.002)).length, .002)

    def test_no_new_degenerate_or_suspended_faces(self):
        for key in ('roof_2', 'roof_9'):
            faces = self.result[key]
            area = np.linalg.norm(np.cross(faces[:, 1] - faces[:, 0],
                                           faces[:, 2] - faces[:, 0]), axis=1)
            self.assertTrue(np.all(area > 1e-7), key)

    def test_suspended_strip_wings_and_crane_reference(self):
        strip = np.array([[4580, 6412], [4600, 6412]])
        self.assertTrue(np.allclose(25.56, heights(self.old['roof_9'], strip), atol=.02))
        self.assertTrue(np.isneginf(heights(self.result['roof_9'], strip)).all())
        self.assertTrue(np.all(np.asarray(self.field.sample(strip[:, 0], strip[:, 1], raw=True)) < 2))
        wings = np.array([[4697, 6394], [4649, 6415]])
        self.assertTrue(np.allclose(11.41, heights(self.result['roof_2'], wings), atol=.02))
        self.assertTrue(np.allclose(11.4, self.field.sample(wings[:, 0], wings[:, 1], raw=True), atol=.05))
        crane = np.array([[4635.4, 6410], [4642.3, 6410], [4640, 6414]])
        self.assertTrue(np.allclose(25.56, heights(self.result['roof_9'], crane), atol=.02))
        self.assertTrue(np.allclose(25.5, self.field.sample(crane[:, 0], crane[:, 1], raw=True), atol=.1))

    def test_six_chimneys_and_other_layers_are_retained(self):
        chimneys = [p for p in self.parts if p['name'] == utilities.SMOKE]
        self.assertEqual(6, len(chimneys))
        points = np.array([p['transform'][4:] for p in chimneys])
        self.assertTrue(np.allclose(21, self.field.sample(points[:, 0], points[:, 1], raw=True), atol=.05))
        self.assertTrue(np.allclose(11.41, heights(self.result['roof_2'], points), atol=.02))
        for key in self.old:
            if key.startswith(('wall_', 'slab_')):
                np.testing.assert_array_equal(self.old[key], self.result[key])

    def test_room_caps_follow_source_and_reference(self):
        cases = [('Baltic_Military_UtilitiesRoom_02', 11.27, [[4629, 6401], [4629, 6413]]),
                 ('Baltic_Military_UtilitiesRoom_03', 11.34, [[4673, 6445], [4679, 6463]])]
        main = next(p for p in self.parts if p['name'] == utilities.MAIN)
        main_shape = utilities._projections(main)
        for name, level, coords in cases:
            with self.subTest(name=name):
                part = next(p for p in self.parts if p['name'] == name)
                expected = source_roof(part).difference(main_shape)
                faces = self.result['roof_2']
                top = unary_union([Polygon(t[:, (0, 2)]) for t in faces
                                   if np.allclose(t[:, 1], level, atol=.005)])
                self.assertLess(expected.symmetric_difference(top).area, .1)
                points = np.array(coords)
                self.assertTrue(np.allclose(level, heights(faces, points), atol=.02))
                self.assertTrue(np.allclose(level, self.field.sample(points[:, 0], points[:, 1], raw=True), atol=.1))
                self.assertLess(top.intersection(main_shape).area, .05)

    def test_room_opening_and_surrounding_ground_remain_open(self):
        part = next(p for p in self.parts if p['name'] == 'Baltic_Military_UtilitiesRoom_02')
        shape = source_roof(part)
        hole = Polygon(shape.interiors[0]).representative_point()
        points = np.array([[hole.x, hole.y], [4685, 6445], [4580, 6412]])
        faces = self.result['roof_2']
        room_faces = faces[np.all(np.isclose(faces[:, :, 1], 11.27, atol=.005), axis=1)]
        self.assertTrue(np.isneginf(heights(room_faces, points)).all())

    def test_room03_does_not_follow_overlying_equipment(self):
        point = np.array([[4673, 6451]])
        self.assertAlmostEqual(15.1, self.field.sample(*point[0], raw=True), delta=.1)
        self.assertAlmostEqual(11.34, heights(self.result['roof_2'], point)[0], delta=.02)


if __name__ == '__main__':
    unittest.main()

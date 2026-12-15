import unittest

import numpy as np
from shapely.geometry import Point, Polygon, box
from shapely.ops import unary_union

from forms import prism
import school_roofs as roofs


def fixture():
    school = box(4184, 3233, 4256, 3281).difference(box(4212, 3256, 4228, 3270))
    pool = box(4161, 3283, 4183, 3312)
    spec = [('221', 'SM_Baltic_Unique_School_F01', 4219.93, 3256.01),
            ('222', 'SM_Baltic_Unique_School_F02', 4219.93, 3256.01),
            ('223', 'SM_Baltic_Unique_School_F03', 4219.93, 3256.01),
            ('233', 'SwimmingPool_F01', 4220.81, 3256.08),
            ('234', 'SwimmingPool_F02', 4220.81, 3256.08)]
    parts = []
    for key, name, x, z in spec:
        shape = pool if name.startswith('Swimming') else school
        parts.append(dict(key='16_12/b/' + key, name=name,
                          transform=[-1, 0, 0, -1, x, z],
                          outlines=[list(shape.exterior.coords)],
                          vertical_bounds_m=[6, 21.05 if name.startswith('Swimming') else
                                             16.61 if name.endswith('F03') else 16.87]))
    parts.extend({'key': str(i), 'name': 'detail', 'transform': [1, 0, 0, 1, 0, 0],
                  'vertical_bounds_m': [6, 9]}
                 for i in range(19))
    roof = np.concatenate([prism(school, bottom=19.48, top=19.8),
                           prism(pool, bottom=19.48, top=19.8)])
    return parts, {'roof_3': roof, 'wall_2': prism(box(4200, 3240, 4201, 3241),
                                                   bottom=13, top=16)}


def top_plan(faces):
    top = faces[np.all(np.isclose(faces[:, :, 1], faces[:, :, 1].max()), axis=1)]
    return unary_union([Polygon(face[:, (0, 2)]) for face in top])


class SchoolRoofsTest(unittest.TestCase):
    def test_the_school_is_registered_without_matching_nearby_groups(self):
        from rules import special
        parts, _ = fixture()
        self.assertEqual('school_roof', special('erangel', parts))
        self.assertIsNone(special('erangel', parts[:-1]))

    def test_courtyard_wall_has_a_thick_inner_reveal(self):
        parts, old = fixture()
        wall = np.array([[[4217.9, 16.01, 3255.96], [4218.29, 19.36, 3256.25],
                          [4217.9, 19.36, 3255.96]]], dtype=np.float32)
        old['wall_2'] = wall
        result = roofs.build(parts, old, None)
        self.assertAlmostEqual(16.87, float(result['wall_2'][:, :, 1].max()), places=2)
        self.assertFalse(top_plan(result['roof_3']).covers(Point(4215, 3260)))

    def test_move_only_school_component_preserving_opening(self):
        parts, old = fixture()
        before = old['roof_3'].copy()
        result = roofs.build(parts, old, None)
        self.assertTrue(roofs.matches('erangel', parts))
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(old['wall_2'], result['wall_2'])
        np.testing.assert_array_equal(before, old['roof_3'])
        school = result['roof_3'][result['roof_3'][:, :, 0].min(axis=1) > 4183.5]
        pool = result['roof_3'][result['roof_3'][:, :, 0].max(axis=1) < 4183.5]
        self.assertAlmostEqual(16.87, float(school[:, :, 1].max()), places=2)
        self.assertAlmostEqual(19.8, float(pool[:, :, 1].max()), places=2)
        self.assertFalse(top_plan(school).covers(Point(4215, 3260)))

    def test_reject_wrong_group_and_pool_overlap(self):
        parts, old = fixture()
        self.assertFalse(roofs.matches('rondo', parts))
        parts[1]['transform'][4] += 1
        self.assertFalse(roofs.matches('erangel', parts))
        self.assertIsNone(roofs.build(parts, old, None))
        parts, old = fixture()
        parts[4]['outlines'] = [list(box(4200, 3240, 4210, 3250).exterior.coords)]
        self.assertIsNone(roofs.build(parts, old, None))

    def test_reject_changed_roof_and_source_height(self):
        parts, old = fixture()
        old['roof_3'] = old['roof_3'].copy()
        old['roof_3'][:, :, 1] += 1
        self.assertIsNone(roofs.build(parts, old, None))
        parts, old = fixture()
        parts[1]['vertical_bounds_m'][1] = 19.8
        self.assertIsNone(roofs.build(parts, old, None))

    def test_reject_joined_components_and_duplicate_keys(self):
        parts, old = fixture()
        bridge = np.array([[old['roof_3'][0, 0], old['roof_3'][-1, 0],
                            old['roof_3'][0, 1]]])
        old['roof_3'] = np.concatenate((old['roof_3'], bridge))
        self.assertIsNone(roofs.build(parts, old, None))
        parts, old = fixture()
        parts[-1] = dict(parts[1])
        self.assertFalse(roofs.matches('erangel', parts))

    def test_reject_nonfinite_source_heights(self):
        for index in (1, 2):
            for value in (float('nan'), float('inf')):
                parts, old = fixture()
                parts[index]['vertical_bounds_m'][1] = value
                self.assertIsNone(roofs.build(parts, old, None))

    def test_clip_only_contained_wall_preserving_features(self):
        parts, old = fixture()
        parts[5] = {'key': 'statue', 'name': 'statue', 'transform': [1, 0, 0, 1, 0, 0],
                    'vertical_bounds_m': [15.96, 21.98],
                    'outlines': [list(box(4192, 3269, 4198, 3272).exterior.coords)]}
        old['wall_2'] = np.array([
            [[4200, 16, 3240], [4204, 16, 3240], [4204, 19.36, 3240]],
            [[4200, 18, 3240], [4204, 18, 3240], [4204, 19.36, 3240]],
            [[4200, 15, 3241], [4204, 15, 3241], [4204, 16, 3241]],
            [[4170, 16, 3290], [4174, 16, 3290], [4174, 19.36, 3290]],
            [[4193, 16, 3270], [4197, 16, 3270], [4197, 19.36, 3270]],
            [[4211, 16, 3260], [4213, 16, 3260], [4213, 19.36, 3260]],
        ], dtype=np.float32)
        original = old['wall_2'].copy()
        result = roofs.build(parts, old, None)
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(original, old['wall_2'])
        wall = result['wall_2']
        for face in original[2:]:
            self.assertTrue(any(np.array_equal(face, candidate) for candidate in wall))
        clipped = wall[np.all(wall[:, :, 2] == 3240, axis=1)]
        self.assertEqual(2, len(clipped))
        self.assertAlmostEqual(16.87, float(clipped[:, :, 1].max()), places=2)
        self.assertAlmostEqual(16, float(clipped[:, :, 1].min()), places=2)


if __name__ == '__main__':
    unittest.main()

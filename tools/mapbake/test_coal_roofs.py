import unittest
import numpy as np
from shapely.geometry import Polygon
from shapely.ops import unary_union
import coal_roofs as repair


def sample():
    body = {'name': repair.BODY, 'transform': [1, 0, 0, 1, 100, 200],
            'origin_height_m': 27.76, 'local_bounds_m': [-17.28, -21.49, -3.88, 18.13, 19.58, 10.4],
            'roof_facets': [{}, {}, {'outlines': [
                [(82.72,178.51), (109.7,178.51), (109.7,204.86),
                 (118.13,204.86), (118.13,219.58), (82.72,219.58)],
                [(98,198), (102,198), (102,202), (98,202)]]}]}
    parts = [body]
    for x, z in repair.ROOF_POSITIONS:
        parts.append({'name': repair.ROOF, 'transform': [1, 0, 0, 1, 100+x, 200+z]})
    for name in ['Metall_Barrel'] + ['SM_DO_CoveredWoodStack'] * 4:
        parts.append({'name': name, 'transform': [1, 0, 0, 1, 100, 200]})
    return parts


class Field:
    def sample(self, east, south, *, raw):
        return np.full(np.shape(east), 38.16 if raw else 27.0)


def projection(faces):
    return unary_union([Polygon(tri[:, (0, 2)]) for tri in faces])


class CoalRoofsTest(unittest.TestCase):
    def test_existing_roof_zero_and_input_are_preserved(self):
        existing = np.array([[[90, 38.16, 190], [92, 38.16, 190],
                              [90, 38.16, 192]]], dtype='<f4')
        old = {'roof_0': existing.copy()}
        result = repair.build(sample(), old, Field())
        self.assertIsNotNone(result)
        np.testing.assert_array_equal(existing, result['roof_0'][:1])
        np.testing.assert_array_equal(existing, old['roof_0'])
        self.assertLess(projection(result['roof_0'][1:]).intersection(
            projection(existing)).area, .001)

    def test_invalid_body_and_missing_field_are_rejected(self):
        parts = sample()
        parts[0]['local_bounds_m'][0] += 1
        self.assertIsNone(repair.build(parts, {}, Field()))
        self.assertIsNone(repair.build(sample(), {}, None))

    def test_missing_roof_preserves_old_and_holes(self):
        old = {'roof_1': np.array([[[90, 38.16, 190], [92, 38.16, 190], [90, 38.16, 192]]], dtype='<f4'),
               'wall_0': np.array([[[90, 30, 190], [90, 35, 190], [92, 30, 190]]], dtype='<f4')}
        result = repair.build(sample(), old, Field())
        self.assertIsNotNone(result)
        self.assertTrue(np.array_equal(old['wall_0'], result['wall_0']))
        self.assertTrue(np.array_equal(old['roof_1'], result['roof_1']))
        added = projection(result['roof_0'])
        self.assertGreater(added.area, 900)
        self.assertLess(added.intersection(Polygon([(98,198),(102,198),(102,202),(98,202)])).area, .001)
        self.assertLess(added.intersection(projection(old['roof_1'])).area, .001)
        self.assertTrue(np.allclose(result['roof_0'][:,:,1], 38.16))

    def test_reject_unknown_and_inconsistent_data(self):
        parts = sample()
        self.assertFalse(repair.matches('erangel', parts))
        parts[-1]['name'] = 'unknown'
        self.assertFalse(repair.matches('vikendi', parts))
        parts = sample()
        parts[1]['transform'][4] += 3
        self.assertFalse(repair.matches('vikendi', parts))
        class Low(Field):
            def sample(self, east, south, *, raw):
                return np.full(np.shape(east), 28.0)
        self.assertIsNone(repair.build(sample(), {}, Low()))
        covered = {'roof_1': np.array([[[82,38.16,178], [120,38.16,178],
                                        [120,38.16,220]],
                                       [[82,38.16,178], [120,38.16,220],
                                        [82,38.16,220]]], dtype='<f4')}
        self.assertIsNone(repair.build(sample(), covered, Field()))


if __name__ == '__main__':
    unittest.main()

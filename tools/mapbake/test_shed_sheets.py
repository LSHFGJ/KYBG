import unittest
from types import SimpleNamespace

import numpy as np

import shed_sheets
from survey import heights


ROOF = 'SM_Baltic_HS_Asbestos_Roof_'
BEAM = 'SM_Baltic_HS_Sheed_Beam_'


def fixture():
    models = {}
    rows = []
    def add(name, bbox, values):
        key = str(len(models))
        models[key] = {'name': name, 'bbox': bbox, 'kind': 'structure'}
        for valueset in values:
            rows.append((f'5_9/b/{len(rows)}', [key, *valueset, 0]))
    add(ROOF+'07', [0, -.24, -.08, 4.85, .24, .09], [
        [.9, 0, 0, 1, 1464.77, 2406.81, 116.9],
        [1, 0, 0, 1, 1460.77, 2406.81, 116.9]])
    add(ROOF+'05', [-.38, -.58, -.02, .38, .58, .03], [
        [1.21, .037, 0, .99, 1467.72, 2405.12, 115.69],
        [1.208, .021, -.005, .966, 1466.09, 2408.48, 115.70]])
    add(ROOF+'06', [-.37, -.51, -.03, .37, .51, .02], [
        [1.29, -.029, 0, -1.098, 1464.73, 2406.13, 116.44],
        [1.29, .025, 0, -1.145, 1464.12, 2407.46, 116.48]])
    add(BEAM+'07', [-.09, -1.41, -.06, .09, 1.41, .06], [
        [-1.26, 0, 0, 0, 1461.99, 2404.74, 113.55],
        [-1.26, 0, 0, 0, 1463.77, 2404.74, 113.55],
        [-1.26, 0, 0, 0, 1465.30, 2404.74, 113.55],
        [1.26, 0, 0, 0, 1469.04, 2404.74, 113.55],
        [-1.26, 0, 0, 0, 1460.92, 2408.84, 113.55]])
    add(BEAM+'09', [-.11, -1.16, -.09, .11, 1.16, .09], [
        [1.21, 0, 0, 0, 1460.97, 2404.73, 113.61],
        [-1.21, 0, 0, 0, 1465.27, 2408.86, 113.61],
        [1.21, 0, 0, 0, 1468.99, 2408.87, 113.61]])
    return SimpleNamespace(slug='deston', models=models,
                           jobs={'5_9': {'instances': rows, 'families': []}})


class Field:
    def sample(self, x, z, *, raw=False):
        return 116.9 - .7 * abs(z-2406.81) if raw else 112.28


class ShedSheetsTest(unittest.TestCase):
    def test_restore_recorded_layout_without_filling_openings(self):
        groups = list(shed_sheets.collect(fixture()))
        self.assertEqual(1, len(groups))
        key, parts = groups[0]
        self.assertEqual('5_9', key)
        result = shed_sheets.restore(parts, {}, Field())
        self.assertIsNotNone(result)
        self.assertEqual(168, len(result['wall_0']))
        self.assertGreater(len(result['roof_0']), 0)
        hits = heights(result['roof_0'], np.array([[1467.72, 2405.12], [1462, 2405.12]]))
        self.assertTrue(np.isfinite(hits[0]))
        self.assertFalse(np.isfinite(hits[1]))
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.isfinite(faces).all())
            self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                                    faces[:, 2]-faces[:, 0]), axis=1) > 0).all())
        walls = result['wall_0']
        lo, hi = walls.min(axis=1), walls.max(axis=1)
        blocked = ((lo[:, 0] <= 1464) & (hi[:, 0] >= 1464) &
                   (lo[:, 2] <= 2406.8) & (hi[:, 2] >= 2406.8) & (lo[:, 1] < 115))
        self.assertFalse(blocked.any())
        self.assertGreater(walls[:, :, 1].min(), 112.0)
        self.assertLess(result['roof_0'][:, :, 1].max(), 117.1)

    def test_reject_missing_post_wrong_map_and_occupied_volume(self):
        snapshot = fixture()
        post = next(row for _, row in snapshot.jobs['5_9']['instances']
                    if snapshot.models[row[0]]['name'] == BEAM+'07')
        post[5] += .4
        self.assertEqual([], list(shed_sheets.collect(snapshot)))
        post[5] -= .4
        snapshot.slug = 'rondo'
        self.assertEqual([], list(shed_sheets.collect(snapshot)))
        snapshot.slug = 'deston'
        parts = list(shed_sheets.collect(snapshot))[0][1]
        self.assertIsNone(shed_sheets.restore([], {}, Field()))
        post = next(p for p in parts if p['name'] == BEAM+'09')
        self.assertIsNone(shed_sheets.restore([p for p in parts if p is not post], {}, Field()))
        obstacle = np.array([[[1464, 114, 2406], [1465, 114, 2406],
                              [1464, 115, 2406]]], dtype='<f4')
        self.assertIsNone(shed_sheets.restore(parts, {'wall_0': obstacle}, Field()))
        class BadField(Field):
            def sample(self, x, z, *, raw=False):
                return 130. if raw else 112.28
        self.assertIsNone(shed_sheets.restore(parts, {}, BadField()))

    def test_reject_family_mixed_with_another_model(self):
        snapshot = fixture()
        rows = snapshot.jobs['5_9']['instances']
        snapshot.models['other'] = {'name': 'unrelated', 'bbox': [0]*6}
        rows.append(('5_9/b/other', ['other', 1, 0, 0, 1, 1463, 2405, 115, 0]))
        snapshot.jobs['5_9']['families'] = [[rows[2][0], '5_9/b/other']]
        self.assertEqual([], list(shed_sheets.collect(snapshot)))


if __name__ == '__main__':
    unittest.main()

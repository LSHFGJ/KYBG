import unittest
import numpy as np
import bungalow_roofs as roofs


def fixture():
    parts = []
    for i in range(68):
        x = 1439.9 + (i % 8) * 3.65
        z = 3354.3 + (i // 8) * 1.35
        height = 47.60 - .852 * abs(z - 3359.6)
        parts.append({'name': roofs.MODULE, 'transform': [1, 0, 0, 1, x, z],
                      'origin_height_m': height,
                      'outlines': [[(x-1.0, z-.6), (x+1.0, z-.6),
                                    (x+1.0, z+.6), (x-1.0, z+.6)]]})
    for name, count in ((roofs.END, 30), (roofs.PILLAR, 46)):
        parts.extend({'name': name, 'transform': [1, 0, 0, 1, 1450, 3359]}
                     for _ in range(count))
    for part in parts:
        if part['name'] == roofs.PILLAR:
            part.update(transform=[-.73, -.002, .003, -1., 1465.56, 3357.89],
                        origin_height_m=46.15,
                        local_bounds_m=[0, -.05, -.05, 8.8, .05, .05])
    for name in (roofs.LEFT, roofs.RIGHT):
        parts.extend({'name': name, 'transform': [0, -1, 1, 0, x, 3359.6]}
                     for x in (1441.62, 1463.81))
    return parts


def rotated_sample():
    parts = fixture()
    center = np.array([1452.715, 3359.6])
    target = np.array([2667.985, 3213.335])
    rotation = np.array([[.1735282, .9848289], [-.9848289, .1735282]])
    for part in parts:
        t = part['transform']
        t[:4] = (np.array(t[:4]).reshape(2, 2) @ rotation).ravel().tolist()
        t[4:] = ((np.array(t[4:]) - center) @ rotation + target).tolist()
        if 'origin_height_m' in part:
            part['origin_height_m'] -= 35.7595
        if 'outlines' in part:
            part['outlines'] = [((np.array(r) - center) @ rotation + target).tolist()
                                for r in part['outlines']]
    beam = next(p for p in parts if p['name'] == roofs.PILLAR)
    beam['transform'] = [-.697, .123, -.174, -.985, 2670.12, 3225.8]
    beam['origin_height_m'] = 11.8
    return parts


class BungalowTest(unittest.TestCase):
    def test_replaces_distorted_roof_preserves_other_layers(self):
        old_roof = np.array([[[1454.2, 46.98, 3357.22], [1452.67, 46.98, 3357.22],
                              [1465.29, 42.42, 3361.4]]], dtype='<f4')
        wall = np.ones((1, 3, 3), dtype='<f4')
        result = roofs.build(fixture(), {'roof_1': old_roof, 'wall_0': wall}, None)
        self.assertIs(result['wall_0'], wall)
        self.assertNotIn('roof_1', result)
        faces = result['roof_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertAlmostEqual(47.72, float(faces[:, :, 1].max()), delta=.05)
        self.assertGreater(float(faces[:, :, 0].max()), 1465)
        # The 46 purlins remain at their source height and span.
        self.assertEqual(24 + 46 * 12, len(faces))
        purlin = faces[24:36]
        self.assertAlmostEqual(46.15, float(purlin[:, :, 1].mean()), delta=.07)
        self.assertAlmostEqual(6.424, float(np.ptp(purlin[:, :, 0])), delta=.02)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue(np.all(area > 0))

    def test_strict_signature_and_bad_geometry(self):
        parts = fixture()
        self.assertTrue(roofs.matches('sanhok', parts))
        self.assertFalse(roofs.matches('rondo', parts))
        self.assertFalse(roofs.matches('sanhok', parts + [{'name': 'SM_DES_HS_Rural_Medium_01_Roof_Sheet_01', 'transform': [1, 0, 0, 1, 0, 0]}]))
        parts[0]['origin_height_m'] += 10
        self.assertIsNone(roofs.build(parts, {}, None))

    def test_rotated_roof_and_invalid_beam_pair(self):
        parts = fixture()
        center = np.array([1452.715, 3359.6])
        rotation = np.array([[0., -1.], [1., 0.]])
        for part in parts:
            t = part['transform']
            t[:4] = (np.array(t[:4]).reshape(2, 2) @ rotation).ravel().tolist()
            t[4:] = ((np.array(t[4:]) - center) @ rotation + center).tolist()
            if 'outlines' in part:
                part['outlines'] = [((np.array(r) - center) @ rotation + center).tolist()
                                    for r in part['outlines']]
        result = roofs.build(parts, {}, None)
        self.assertAlmostEqual(47.72, float(result['roof_0'][:, :, 1].max()), delta=.05)
        right = next(p for p in parts if p['name'] == roofs.RIGHT)
        right['transform'][4] += 1
        self.assertIsNone(roofs.build(parts, {}, None))

    def test_purlin_bounds_must_match_source(self):
        parts = fixture()
        next(p for p in parts if p['name'] == roofs.PILLAR)['local_bounds_m'][3] = 30
        self.assertIsNone(roofs.build(parts, {}, None))

    def test_sample_cross_beam_follows_roof_and_stays_within_eaves(self):
        parts = rotated_sample()
        frame = roofs._frame(parts)
        (start, end, low, high), slope, ridge = roofs._fit(parts, frame)
        beam = roofs.build(parts, {}, None)['roof_0'][24:36].reshape(-1, 3)
        xy = beam[:, (0, 2)] - frame[0]
        along, cross = xy @ frame[1], xy @ frame[2]
        self.assertTrue(np.all((along >= start-.002) & (along <= end+.002)))
        self.assertTrue(np.all((cross >= low-.002) & (cross <= high+.002)))
        clearance = ridge + slope * abs(cross) - beam[:, 1]
        self.assertGreater(float(clearance.min()), 0)
        self.assertLess(float(clearance.max()), .26)

    def test_displaced_purlin_rejects_whole_group(self):
        parts = rotated_sample()
        next(p for p in parts if p['name'] == roofs.PILLAR)['transform'][4] += 50
        self.assertIsNone(roofs.build(parts, {}, None))

        parts = rotated_sample()
        next(p for p in parts if p['name'] == roofs.PILLAR)['origin_height_m'] -= 5
        self.assertIsNone(roofs.build(parts, {}, None))

    def test_eave_parallel_beam_is_inset(self):
        ends = np.array([[12.74, 6.14], [6.32, 6.14]])
        clipped = roofs._clip(ends, (-13, 13.06, -6.25, 6.19))
        self.assertIsNotNone(clipped)
        np.testing.assert_allclose(clipped[:, 1], [6.13, 6.13])
        np.testing.assert_allclose(clipped[:, 0], ends[:, 0])

    def test_ridge_crossing_beam_is_split_at_peak(self):
        frame = (np.array([0., 0.]), np.array([1., 0.]), np.array([0., 1.]))
        fit = ((-13., 13., -6., 6.), -.85, 10.)
        mesh = roofs.Mesh({'transform': [1, 0, 0, 1, 0, 0], 'origin_height_m': 0})
        roofs._purlin(mesh, np.array([[0., -2.], [0., 2.]]), frame, fit=fit)
        beam = mesh.faces('roof_0')
        self.assertEqual(24, len(beam))
        self.assertAlmostEqual(9.86, float(beam[:, :, 1].max()), delta=.05)
        self.assertLess(float(beam[:, :, 1].min()), 8.2)


if __name__ == '__main__':
    unittest.main()

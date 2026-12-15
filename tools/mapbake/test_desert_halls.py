import unittest
from pathlib import Path
import numpy as np
from desert_halls import BODY, matches, build, _fit
from rebuild import _faces
from snapshot import Snapshot
from tiled_pipeline import architecture
from tiled_pipeline.resources import bounds, parse_key


def _cart_group(groups):
    for group in groups:
        names = {p['name'] for p in group['parts']}
        if {'TractorGunnyBag_cart', BODY} <= names:
            return group
    raise ValueError('cart warehouse group missing')


def _low_faces(faces, limit):
    return (face for face in faces if face[:, 1].max() <= limit)


class DesertHallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        root = Path('target/atlas-input/miramar')
        if not root.exists():
            raise unittest.SkipTest('offline Miramar sample unavailable')
        snap = Snapshot(root, Path('target/atlas-glb/miramar'))
        key = '13_29'
        data = architecture.realize(snap.jobs[key], snap.models, bounds(parse_key(key), snap.field.origin))
        body = architecture.geometry(data, snap.field)
        group = next(g for g in body['groups'] if any(p['name'] == BODY for p in g['parts']))
        cls.parts = group['parts']
        cls.old = _faces([n for n in body['nodes'] if n['group'] == group['id']], (body['groups'], snap.field))
        cls.field = snap.field

    def test_rejects_other_map_and_unknown_part(self):
        self.assertTrue(matches('miramar', self.parts))
        self.assertFalse(matches('erangel', self.parts))
        self.assertFalse(matches('miramar', self.parts + [dict(name='Forklift', transform=[1, 0, 0, 1, 0, 0])]))
        self.assertTrue(matches('miramar', [dict(name=p['name'], transform=p['transform']) for p in self.parts]))

    def test_real_sample_preserves_layers_and_calibrates_roof(self):
        body = next(p for p in self.parts if p['name'] == BODY)
        left, right, coef = _fit(self.parts, body)
        self.assertLess(left, right)
        self.assertAlmostEqual(12.72, body['local_bounds_m'][5], places=2)
        t = np.asarray(body['transform'])
        ridge_local = np.array([(left+right)/2, 0.]) @ t[:4].reshape(2, 2) + t[4:]
        surface = self.field.sample(*ridge_local, raw=True)
        self.assertLess(abs(surface-coef[0]), 1.5)
        new = build(self.parts, self.old)
        self.assertIn('roof_0', new)
        self.assertFalse(np.array_equal(self.old['roof_0'], new['roof_0']))
        for key in self.old:
            if not key.startswith(('roof_', 'wall_')):
                np.testing.assert_array_equal(self.old[key], new[key])
            if key.startswith('wall_'):
                retained = {triangle.tobytes() for triangle in new[key]}
                low = self.old[key][self.old[key][:, :, 1].max(axis=1) < coef[0]-5]
                self.assertTrue(all(triangle.tobytes() in retained for triangle in low))
        for faces in new.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertGreater(len(faces), 0)
            self.assertTrue((np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1) > 0).all())

    def test_rejects_inconsistent_panel_heights(self):
        altered = [dict(p) for p in self.parts]
        next(p for p in altered if p['name'].endswith('panels_01'))['origin_height_m'] += 100
        with self.assertRaises(ValueError):
            build(altered, self.old)

    def test_rejects_multiple_bodies_and_missing_layers(self):
        body = next(p for p in self.parts if p['name'] == BODY)
        self.assertFalse(matches('miramar', self.parts + [body]))
        for prefix in ('roof_', 'wall_'):
            old = {k: v for k, v in self.old.items() if not k.startswith(prefix)}
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                build(self.parts, old)

    def test_rejects_prop_height_roof_overlap(self):
        body = next(p for p in self.parts if p['name'] == BODY)
        level = body['origin_height_m']
        prop = dict(name='TractorGunnyBag_cart', transform=[1, 0, 0, 1, 0, 0],
                    vertical_bounds_m=[level, level + 2])
        roof = np.array([[[0, level, 0]] * 3], dtype='<f4')
        with self.assertRaisesRegex(ValueError, 'roof overlaps prop height'):
            build(self.parts + [prop], dict(self.old, roof_99=roof))

    def test_known_low_prop_keeps_its_geometry(self):
        prop = dict(name='TractorGunnyBag_cart', transform=[1, 0, 0, 1, 0, 0],
                    origin_height_m=next(p for p in self.parts if p['name'] == BODY)['origin_height_m'],
                    local_bounds_m=[-1.76, -1.59, 0, 1.76, 4.6, 2.3])
        prop['vertical_bounds_m'] = [prop['origin_height_m'], prop['origin_height_m'] + 2.3]
        parts = self.parts + [prop]
        self.assertTrue(matches('miramar', parts))
        marker = np.array([[[0, prop['origin_height_m'], 0]] * 3], dtype='<f4')
        old = dict(self.old, wall_99=marker)
        new = build(parts, old)
        np.testing.assert_array_equal(marker, new['wall_99'])
        prop['vertical_bounds_m'][1] += 100
        with self.assertRaises(ValueError):
            build(parts, old)

    def test_cart_family_retains_low_faces(self):
        snap = Snapshot(Path('target/atlas-input/miramar'), Path('target/atlas-glb/miramar'))
        key = '14_25'
        data = architecture.realize(snap.jobs[key], snap.models, bounds(parse_key(key), snap.field.origin))
        geometry = architecture.geometry(data, snap.field)
        group = _cart_group(geometry['groups'])
        parts = group['parts']
        old = _faces([n for n in geometry['nodes'] if n['group'] == group['id']], (geometry['groups'], snap.field))
        new = build(parts, old)
        limit = max(p['vertical_bounds_m'][1] for p in parts if p['name'] == 'TractorGunnyBag_cart') + 1
        for key, faces in old.items():
            if key.startswith('wall_'):
                retained = {face.tobytes() for face in new[key]}
                self.assertTrue(all(face.tobytes() in retained for face in _low_faces(faces, limit)))
            elif not key.startswith('roof_'):
                np.testing.assert_array_equal(faces, new[key])


if __name__ == '__main__':
    unittest.main()

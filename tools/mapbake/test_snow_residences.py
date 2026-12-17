import copy
import unittest

import numpy as np

import snow_residences as subject


def _parts():
    parts = [dict(name=name, transform=[1., 0., 0., 1., 100., 200.])
             for name, count in subject.NAMES.items() for _ in range(count)]
    for suffix, cut in zip(('1F', '2F', 'R1'), subject.CUTS):
        p = next(p for p in parts if p['name'] == subject.PREFIX + suffix)
        p.update(origin_height_m=40., sections=[dict(height_m=40. + cut)])
    chimney = next(p for p in parts if p['name'] == subject.CHIMNEY)
    chimney['transform'][4:] = [97.34, 205.]
    chimney['sections'] = [dict(height_m=40. + subject.TOP)]
    return parts


def _storeys(parts):
    chimney = next(p for p in parts if p['name'] == subject.CHIMNEY)
    storeys = [dict(level=i, base=40. + z, parts=[p]) for i, (z, p) in enumerate(zip(
        (.54, 4.05, 7.55, subject.TOP),
        [next(p for p in parts if p['name'] == subject.PREFIX + s) for s in ('1F', '2F', 'R1')] + [chimney]))]
    return storeys


def _plate(z):
    from forms import Mesh
    mesh = Mesh(dict(transform=[1, 0, 0, 1, 100, 200], origin_height_m=40))
    mesh.box((-8, z-.22, -8), (8, z, 8), role='slab')
    return mesh.faces('slab_0')


def fixture():
    parts = _parts()
    group = dict(storeys=_storeys(parts), doors=[], details=[], fixtures=[])
    old = {f'slab_{i}': _plate(z) for i, z in enumerate((.54, 4.05, 7.55, subject.TOP))}
    old.update(wall_0=old['slab_0'].copy(), wall_2=old['slab_2'].copy(),
               wall_3=old['slab_3'].copy(), roof_3=old['slab_3'].copy())
    return parts, old, group


class SnowResidenceTests(unittest.TestCase):
    def test_removes_only_spurious_plate_and_relabels_roof(self):
        parts, old, group = fixture()
        result = subject.build(parts, old, None, group=group)
        self.assertIsNotNone(result)
        self.assertEqual(set(old) - {'slab_3', 'wall_3', 'roof_3'} | {'roof_2'}, set(result))
        np.testing.assert_array_equal(old['slab_2'], result['slab_2'])
        np.testing.assert_array_equal(old['roof_3'], result['roof_2'])
        np.testing.assert_array_equal(np.concatenate((old['wall_2'], old['wall_3'])), result['wall_2'])

    def test_rejects_access_and_changed_geometry(self):
        parts, old, group = fixture()
        self.assertIsNone(subject.build(parts, old, None))
        for key, entry in [('doors', {'height_m': 50.98}),
                           ('details', {'name': 'stair', 'vertical_bounds_m': [49., 51.]}),
                           ('fixtures', {'name': 'unknown', 'vertical_bounds_m': [50., 51.]})]:
            changed = copy.deepcopy(group)
            changed[key].append(entry)
            self.assertIsNone(subject.build(parts, old, None, group=changed))
        changed = dict(old, slab_3=old['slab_3'] + [1, 0, 0])
        self.assertIsNone(subject.build(parts, changed, None, group=group))
        self.assertIsNone(subject.build(parts, dict(old, stair_3=old['slab_3']), None, group=group))
        self.assertIsNone(subject.build(parts, dict(old, roof_3=np.full((1, 3, 3), np.nan)), None, group=group))
        chimney = next(p for p in parts if p['name'] == subject.CHIMNEY)
        chimney['sections'][0]['height_m'] += 1
        self.assertIsNone(subject.build(parts, old, None, group=group))

    def test_rejects_mixed_or_moved_families(self):
        parts, old, group = fixture()
        self.assertFalse(subject.matches('erangel', parts))
        self.assertFalse(subject.matches('vikendi', parts + [dict(name='unknown')]))
        parts[0]['transform'][4] += 1
        self.assertFalse(subject.matches('vikendi', parts))
        self.assertIsNone(subject.build(parts, old, None, group=group))


if __name__ == '__main__':
    unittest.main()

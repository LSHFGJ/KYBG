import unittest

import numpy as np

import outer_castle
from forms import Mesh
from test_castle_spans import hits


def representative_parts():
    prefix = 'SM_VK_Castle_Bridge_'
    base = [0.9848, -0.1736, 0.1736, 0.9848]
    points = [(-0.9823, 0.1874, -0.1874, -0.9823, 5255.06, 5268.24),
              (-0.3151, -0.9491, 0.949, -0.3151, 5251.59, 5248.52),
              (0.9823, -0.1874, 0.1874, 0.9823, 5256.18, 5247.71),
              (0.3151, 0.9491, -0.949, 0.3151, 5259.65, 5267.43)]
    tops = [(0.8862, -0.1563, 0.1736, 0.9848, 5257.48, 5257.4),
            (-0.8862, 0.1562, -0.1736, -0.9848, 5258.85, 5264.85),
            (0.8862, -0.1563, 0.1736, 0.9848, 5253.63, 5258.07),
            (-0.8862, 0.1562, -0.1736, -0.9848, 5256.84, 5253.46),
            (-0.8862, 0.1562, -0.1736, -0.9848, 5254.97, 5265.53)]
    records = [('A02', base + [5255.61, 5257.98]),
               ('A03', base + [5255.62, 5257.97]),
               ('A01', [-v for v in base] + [5255.62, 5257.97]),
               ('A01', base + [5255.61, 5257.98])]
    records += [('EdgeDetail_01', list(t)) for t in points for _ in range(2)]
    records += [('EdgeDetail_02', list(t)) for t in tops]
    heights = [52.29]*4 + [54.74, 46.18, 55.27, 46.90,
                            54.74, 46.37, 46.65, 55.21] + [68.72]*4 + [68.73]
    return [dict(name=prefix+n, transform=list(t), origin_height_m=h)
            for (n, t), h in zip(records, heights)]


def surveyed_roof():
    # Extents from the real 20_20 roof: ±45m longitudinally, ±14.39m sideways.
    local = np.array([[[0, -1], [1, -1], [0, 1]],
                      [[-45, 0], [-44, 0], [-44, 1]],
                      [[45, 0], [44, 1], [44, 0]],
                      [[-10, -14.39], [-9, -14], [-10, -14]],
                      [[10, 14.39], [9, 14], [10, 14]]], dtype=float)
    xy = local @ np.array([[.9848, -.1736], [.1736, .9848]]) + [5255.61, 5257.98]
    return np.stack((xy[:, :, 0], np.full(xy.shape[:2], 69.68), xy[:, :, 1]), axis=2).astype('<f4')


def bridge_parts():
    parts = representative_parts()
    for part in parts:
        suffix = part['name'].split('_')[-1]
        if suffix not in ('A01', 'A02'):
            continue
        side = ([(16.35, 9.8), (27., 9.8), (29., 12.), (45.05, 12.)]
                if suffix == 'A01' else
                [(-16.35, 9.8), (-6., 9.8), (-3., 14.3), (3., 14.3),
                 (6., 9.8), (16.35, 9.8)])
        ring = side + [(u, -v) for u, v in reversed(side)]
        mesh = Mesh(part)
        part['outlines'] = [mesh.world([(u, 0, v) for u, v in ring])[:, [0, 2]].tolist()]
        lo, hi = ((24.5, 45.) if suffix == 'A01' else (-8.2, 8.2))
        points = mesh.world([(lo, 0, -8), (lo, 0, 8), (hi, 0, 8), (hi, 0, -8)])[:, [0, 2]]
        part['sections'] = [dict(height_m=46.39, segments=[[*points[0], *points[1]],
                                                            [*points[2], *points[3]]])]
        part['local_bounds_m'] = ([16.35, -12.06, -23.6, 45.05, 12.06, 2.85]
                                  if suffix == 'A01' else
                                  [-16.35, -14.39, -23.6, 16.35, 14.39, 2.85])
    return parts


class Ground:
    def sample(self, east, south, *, raw):
        return 47.2


def surveyed_old(parts):
    mesh = Mesh(parts[0])
    mesh.box((-26.4, 0, -2), (-26.1, 3, 2))  # Spurious wall across the bridge.
    mesh.box((-2, 0, 7.2), (2, 3, 7.7))  # Tower side wall.
    wall = mesh.faces('wall_0')
    mesh = Mesh(parts[0])
    mesh.box((-2, 2.18, -11), (2, 2.4, 11), role='slab')
    return {'roof_2': surveyed_roof(), 'wall_0': wall, 'slab_1': mesh.faces('slab_0')}


def wall_hits(faces, origin, direction):
    a = faces[:, 0].astype(float)
    e1, e2 = faces[:, 1] - a, faces[:, 2] - a
    h = np.cross(direction, e2)
    det = np.einsum('ij,ij->i', e1, h)
    nonzero = np.abs(det) > 1e-9
    inv = np.divide(1, det, out=np.zeros_like(det), where=nonzero)
    v = origin - a
    u = inv * np.einsum('ij,ij->i', v, h)
    q = np.cross(v, e1)
    w = inv * np.einsum('j,ij->i', direction, q)
    distance = inv * np.einsum('ij,ij->i', e2, q)
    return distance[nonzero & (u >= 0) & (w >= 0) & (u+w <= 1) & (distance >= 0) & (distance <= 88)]


class OuterCastleTest(unittest.TestCase):
    def test_reconstructs_open_centerline_at_confirmed_deck_height(self):
        parts = bridge_parts()
        old = surveyed_old(parts)
        out = outer_castle.build(parts, old, Ground())
        self.assertIsNotNone(out)
        mesh = Mesh(parts[0])
        origin = mesh.world([(-44, 2.34, 0)])[0]
        direction = mesh.basis[0]
        self.assertTrue(len(wall_hits(old['wall_0'], origin, direction)))
        for name, faces in out.items():
            if name.startswith('wall'):
                self.assertFalse(len(wall_hits(faces, origin, direction)))
        for u in np.linspace(-44, 44, 89):
            x, _, z = mesh.world([(u, 0, 0)])[0]
            heights = hits(out['deck_0'], x, z)
            self.assertTrue(any(abs(h-53.13) < .01 for h in heights), u)
            for name, faces in out.items():
                if name.startswith(('slab', 'wall')):
                    self.assertFalse(any(53.14 < h < 55.13 for h in hits(faces, x, z)), (u, name))
        x, _, z = mesh.world([(0, 0, 8)])[0]
        self.assertTrue(hits(out['slab_1'], x, z))
        self.assertTrue(len(out['roof_2']))
        self.assertLess(float(out['wall_0'][:, :, 1].min()), 47.2)

    def test_discards_triangles_that_collapse_at_output_precision(self):
        parts = bridge_parts()
        old = surveyed_old(parts)
        tiny = np.array([[[5255.61, 53, 5257.98], [5255.6101, 53, 5257.98],
                          [5255.61, 54, 5257.98]]])
        old['wall_0'] = np.concatenate((old['wall_0'], tiny))
        result = outer_castle.build(parts, old, Ground())
        for faces in result.values():
            cross = np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0])
            self.assertTrue(np.all(np.any(cross != 0, axis=1)))

    def test_rejects_invalid_support_terrain(self):
        class BadGround:
            def sample(self, east, south, *, raw):
                return float('nan')
        self.assertIsNone(outer_castle.build(bridge_parts(), surveyed_old(bridge_parts()), BadGround()))

    def test_trims_spurious_high_roof_but_keeps_tower_and_other_layers(self):
        parts = bridge_parts()
        faces = surveyed_roof()
        walls = np.array([[[5255, 47, 5257], [5255, 48, 5257], [5255, 47, 5258]]], dtype='<f4')
        old = surveyed_old(parts)
        old['wall_0'] = walls
        result = outer_castle.build(parts, old, Ground())
        self.assertEqual(1, len(result['roof_2']))
        np.testing.assert_array_equal(faces[:1], result['roof_2'])
        np.testing.assert_array_equal(walls, result['wall_0'][:len(walls)])

    def test_clips_triangles_crossing_the_tower_boundary(self):
        parts = bridge_parts()
        crossing = np.array([[[5240, 69.68, 5258], [5270, 69.68, 5258],
                              [5255, 69.68, 5260]]], dtype='<f4')
        roof = np.concatenate([crossing, surveyed_roof()[1:]])
        old = surveyed_old(parts)
        old['roof_2'] = roof
        result = outer_castle.build(parts, old, Ground())['roof_2']
        axis = np.array([.9848, -.1736])
        distance = (result[:, :, [0, 2]] - [5255.61, 5257.98]) @ axis
        self.assertTrue((np.abs(distance) <= 3.101).all())
        self.assertTrue(len(result) > 0)
        self.assertEqual(np.dtype('<f4'), result.dtype)
        area = np.cross(result[:, 1]-result[:, 0], result[:, 2]-result[:, 0])
        self.assertTrue((np.linalg.norm(area, axis=1) > 0).all())

    def test_rotated_second_castle_retains_tower_and_rejects_mixed_group(self):
        parts = bridge_parts()
        old = surveyed_old(parts)
        old_center = np.array([5255.61, 5257.98])
        new_center = np.array([5409.38, 4922.39])
        old_basis = np.array([[.9848, -.1736], [.1736, .9848]])
        new_basis = np.array([[-.0872, -.9962], [.9962, -.0872]])
        rotation = np.linalg.inv(old_basis) @ new_basis
        for part in parts:
            transform = np.array(part['transform'])
            transform[:4] = (transform[:4].reshape(2, 2) @ rotation).ravel()
            transform[4:] = (transform[4:]-old_center) @ rotation + new_center
            part['transform'] = transform.tolist()
            part['origin_height_m'] -= .86
            if 'outlines' in part:
                part['outlines'] = [((np.asarray(r)-old_center) @ rotation + new_center).tolist()
                                    for r in part['outlines']]
                for section in part['sections']:
                    coords = np.asarray(section['segments']).reshape(-1, 2)
                    section['segments'] = ((coords-old_center) @ rotation + new_center).reshape(-1, 4).tolist()
                    section['height_m'] -= .86
        for name, faces in old.items():
            faces = faces.astype(float)
            faces[:, :, [0, 2]] = (faces[:, :, [0, 2]] - old_center) @ rotation + new_center
            faces[:, :, 1] -= .86
            old[name] = faces
        self.assertTrue(outer_castle.matches('vikendi', parts))
        result = outer_castle.build(parts, old, Ground())
        self.assertEqual(1, len(result['roof_2']))
        self.assertAlmostEqual(52.27, float(result['deck_0'][:, :, 1].max()), places=2)
        parts.append(dict(name='SM_VK_Castle_Bridge_B01', transform=[1]*6))
        self.assertFalse(outer_castle.matches('vikendi', parts))
        self.assertIsNone(outer_castle.build(parts, old, Ground()))

    def test_accepts_rotated_decoration_near_tower(self):
        parts = representative_parts()
        parts[4]['transform'][:4] = [0, 1, -1, 0]
        self.assertTrue(outer_castle.matches('vikendi', parts))

    def test_rejects_incomplete_original_roof(self):
        parts = bridge_parts()
        old = surveyed_old(parts)
        old['roof_2'] = old['roof_2'][:1]
        self.assertIsNone(outer_castle.build(parts, old, Ground()))

    def test_rejects_degenerate_decoration_transform(self):
        parts = representative_parts()
        parts[4]['transform'][:4] = [0, 0, 0, 0]
        self.assertFalse(outer_castle.matches('vikendi', parts))

    def test_rejects_decoration_outside_tower(self):
        parts = representative_parts()
        parts[4]['transform'][4] += 100
        self.assertFalse(outer_castle.matches('vikendi', parts))

    def test_rejects_roof_extending_to_unrelated_structure(self):
        parts = bridge_parts()
        old = surveyed_old(parts)
        old['roof_2'][1, 0, 0] = 6000
        self.assertIsNone(outer_castle.build(parts, old, Ground()))

    def test_rejects_changed_heights_and_unexpected_roof(self):
        parts = bridge_parts()
        old = surveyed_old(parts)
        parts[0]['origin_height_m'] = float('nan')
        self.assertIsNone(outer_castle.build(parts, old, Ground()))
        parts = bridge_parts()
        parts[-1]['origin_height_m'] += 1
        self.assertIsNone(outer_castle.build(parts, old, Ground()))
        parts = bridge_parts()
        old['roof_2'] -= 10
        self.assertIsNone(outer_castle.build(parts, old, Ground()))

    def test_rejects_unexpected_support_or_slab(self):
        parts = bridge_parts()
        old = surveyed_old(parts)
        parts[0]['local_bounds_m'][0] += 1
        self.assertIsNone(outer_castle.build(parts, old, Ground()))
        parts = bridge_parts()
        old['slab_1'][:, :, 1] += 1
        self.assertIsNone(outer_castle.build(parts, old, Ground()))

    def test_rejects_wrong_map_and_mixed_family(self):
        parts = representative_parts()
        self.assertTrue(outer_castle.matches('vikendi', parts))
        self.assertFalse(outer_castle.matches('rondo', parts))
        self.assertFalse(outer_castle.matches('vikendi', parts + [dict(name='other', transform=[1]*6)]))
        parts[4]['transform'][4] += 100
        self.assertFalse(outer_castle.matches('vikendi', parts))
        parts = representative_parts()
        parts[0]['transform'][4] += 1
        self.assertFalse(outer_castle.matches('vikendi', parts))


if __name__ == '__main__':
    unittest.main()

import inspect
import unittest
import numpy as np

import canal_spans
from forms import Mesh

SITES = (
    ([.585, -.41, .574, .819, 6407.12, 3438.44], 3.04),
    ([.63, -.412, .547, .837, 6486.76, 3383.88], 2.35),
)
BOUNDS = [-16., -12.34, -4.3, 16., 12.34, .33]


def part(site=SITES[0]):
    return {'name': 'SM_NE_Bridge_Wide24m', 'transform': site[0],
            'origin_height_m': site[1], 'local_bounds_m': BOUNDS}


def old_mesh(p):
    mesh = Mesh(p)
    mesh.box((-16, -4.3, -12.34), (16, .33, 12.34))
    return {'wall_0': mesh.faces('wall_0'), 'roof_0': mesh.faces('wall_0')[:6]}


class Field:
    def __init__(self, p):
        self.mesh = Mesh(p)
        self.inverse = np.linalg.inv(self.mesh.basis)

    def sample(self, east, south, *, raw=False):
        x = (np.array([east, self.mesh.origin[1], south]) - self.mesh.origin) @ self.inverse
        if raw:
            return self.mesh.origin[1] + .36
        # Representative surveyed profile: depression under the bridge and banks.
        return self.mesh.origin[1] - .65 + .025 * min(abs(x[0]), 20)


class CanalSpansTest(unittest.TestCase):
    def test_sample_uses_three_positional_arguments(self):
        signature = inspect.signature(canal_spans._sample)
        positional = [p for p in signature.parameters.values()
                      if p.kind in (p.POSITIONAL_ONLY, p.POSITIONAL_OR_KEYWORD)]
        self.assertEqual(3, len(positional))
        p = part()
        self.assertAlmostEqual(.36, canal_spans._sample(Mesh(p), Field(p), (0, 0), raw=True))

    def test_both_banks_join_ground_on_five_axes(self):
        p = part()
        field = Field(p)
        base = field.sample

        def terrain(east, south, raw=False):
            local = (np.array([east, field.mesh.origin[1], south]) -
                     field.mesh.origin) @ field.inverse
            if not raw and abs(abs(local[0]) - 18.) < .01:
                return field.mesh.origin[1] + .28
            if not raw and abs(abs(local[0]) - 20.) < .01:
                bump = .15 if abs(local[2] + 5.) < .01 else 0.
                return field.mesh.origin[1] - .1 + .003 * local[2] + bump
            return base(east, south, raw=raw)

        field.sample = terrain
        result = canal_spans.build([p], old_mesh(p), field)
        self.assertIsNotNone(result)
        local = (result['deck_0'] - field.mesh.origin) @ field.inverse
        points = local.reshape(-1, 3)
        for sign in (-1, 1):
            for z in (-10., -5., 0., 5., 10.):
                bump = .15 if z == -5. else 0.
                for x, height in ((16., .33), (18., .31), (20., -.15 + .003*z + bump)):
                    at = points[np.isclose(points[:, 0], sign*x, atol=.002) &
                                np.isclose(points[:, 2], z, atol=.002)]
                    self.assertAlmostEqual(height, at[:, 1].max(), delta=.002)

    def test_real_placements_replace_solid_with_open_bridge_and_join_banks(self):
        for site in SITES:
            p = part(site)
            self.assertTrue(canal_spans.matches('rondo', [p]))
            result = canal_spans.build([p], old_mesh(p), Field(p))
            self.assertIsNotNone(result)
            self.assertEqual({'deck_0'}, set(result))
            triangles = result['deck_0']
            self.assertEqual(np.dtype('<f4'), triangles.dtype)
            area = np.linalg.norm(np.cross(triangles[:, 1] - triangles[:, 0],
                                           triangles[:, 2] - triangles[:, 0]), axis=1)
            self.assertTrue(np.all(area > 1e-5))
            local = (triangles - Mesh(p).origin) @ np.linalg.inv(Mesh(p).basis)
            self.assertAlmostEqual(-20., local[:, :, 0].min(), delta=.002)
            self.assertAlmostEqual(20., local[:, :, 0].max(), delta=.002)
            self.assertLessEqual(np.abs(local[:, :, 2]).max(), 11.501)
            self.assertGreater(local[:, :, 1].min(), -1.)
            for x in (-16., 16.):
                for z in (-10., 0., 10.):
                    vertices = local.reshape(-1, 3)
                    seam = vertices[np.isclose(vertices[:, 0], x, atol=.002) &
                                    np.isclose(vertices[:, 2], z, atol=.002)]
                    self.assertAlmostEqual(.33, seam[:, 1].max(), delta=.002)
            for end in (-20., 20.):
                edge = local[np.isclose(local[:, :, 0], end, atol=.002)]
                self.assertAlmostEqual(-.2, edge[:, 1].max(), delta=.002)

    def test_unknown_or_mixed_groups_do_not_match(self):
        p = part()
        self.assertFalse(canal_spans.matches('erangel', [p]))
        self.assertFalse(canal_spans.matches('rondo', [p, p]))
        q = {**p, 'transform': [1, 0, 0, 1, 0, 0]}
        self.assertFalse(canal_spans.matches('rondo', [q]))
        self.assertFalse(canal_spans.matches('rondo', [{**p, 'name': 'SM_NE_Bridge_Wide24m_Off'}]))

    def test_unexpected_geometry_or_field_is_left_untouched(self):
        p = part()
        self.assertIsNone(canal_spans.build([p], {}, Field(p)))
        self.assertIsNone(canal_spans.build([{**p, 'local_bounds_m': [0]*6}], old_mesh(p), Field(p)))
        field = Field(p)
        field.sample = lambda east, south, raw=False: 50.
        self.assertIsNone(canal_spans.build([p], old_mesh(p), field))


if __name__ == '__main__':
    unittest.main()

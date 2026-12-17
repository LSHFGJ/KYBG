import unittest
from unittest.mock import patch

import numpy as np
from shapely.geometry import LineString, Point
from shapely.ops import unary_union

import dock_frames
import karakin_forms as forms


def part(name, transform, height, *, bounds, outlines=None):
    return dict(name=name, transform=transform, origin_height_m=height,
                local_bounds_m=bounds, outlines=outlines or [])


def section(faces, height):
    lines = []
    for triangle in faces:
        points = []
        for a, b in zip(triangle, np.roll(triangle, -1, axis=0)):
            if (a[1] <= height < b[1]) or (b[1] <= height < a[1]):
                point = a + (b - a) * ((height - a[1]) / (b[1] - a[1]))
                points.append(point[[0, 2]])
        if len(points) == 2 and not np.array_equal(*points):
            lines.append(LineString(points))
    return unary_union(lines)


class KarakinFormsTest(unittest.TestCase):
    def setUp(self):
        self.parts = [
            part(forms.SHED, [1, 0, 0, 1, 1529.85, 1267.03], 3.34, bounds=[]),
            part(forms.SHED, [1, 0, 0, 1, 1528.04, 1249.25], 3.34, bounds=[]),
            part(dock_frames.BASE, [.745, -.088, .088, .745, 1547.17, 1243.56],
                 -8.19, bounds=dock_frames.BOUNDS[dock_frames.BASE]),
            part(dock_frames.TOP, [-.025, -.649, .649, -.025, 1547.1, 1243.56],
                 -7.62, bounds=dock_frames.BOUNDS[dock_frames.TOP]),
            part(forms.SEA, [1, 0, 0, 1, 1553.92, 1284.97], 3.27,
                 bounds=[-24, -64, -4.8, 0, 0, 0],
                 outlines=[[(1530, 1221), (1554, 1221), (1554, 1285), (1530, 1285)]])]

    def test_match_requires_reviewed_family_and_location(self):
        brief = [{k: p[k] for k in ('name', 'transform')} for p in self.parts]
        self.assertTrue(forms.matches('karakin', brief))
        self.assertFalse(forms.matches('haven', brief))
        self.assertFalse(forms.matches('karakin', brief[:-1]))
        brief[-1]['transform'] = [1, 0, 0, 1, 0, 0]
        self.assertFalse(forms.matches('karakin', brief))

    def test_components_keep_individual_heights_and_outline(self):
        fake = np.array([[[0, 0, 0], [1, 0, 0], [0, 1, 0]]], dtype='<f4')
        with patch.object(forms, '_shed', return_value={'roof_0': fake}) as shed:
            out = forms.build(self.parts, {'wall_0': fake}, object())
        self.assertEqual(2, shed.call_count)
        self.assertEqual(2, len(out['roof_0']))
        self.assertAlmostEqual(3.27, float(out['deck_0'][:, :, 1].max()), places=2)
        self.assertAlmostEqual(-1.53, float(out['wall_0'][:, :, 1].min()), delta=.2)
        self.assertAlmostEqual(35.57, float(out['wall_0'][:, :, 1].max()), delta=.4)
        self.assertTrue(all(np.isfinite(v).all() for v in out.values()))

    def test_crane_supports_land_on_pier_and_join_top(self):
        base = forms._crane(self.parts[2], deck_height=3.27)['wall_0']
        top = forms._crane(self.parts[3], deck_height=3.27)['wall_0']
        self.assertAlmostEqual(3.27, float(base[:, :, 1].min()), delta=.08)
        bottom = section(base, 3.30)
        for point in ((1545.64, 1240.94), (1546.30, 1246.47),
                      (1548.04, 1240.65), (1548.70, 1246.19)):
            self.assertLess(bottom.distance(Point(point)), .45)
        base_ring, top_roots = section(base, 17.93), section(top, 17.93)
        for point in ((1546.159, 1243.596), (1547.1, 1243.56),
                      (1548.041, 1243.524)):
            self.assertLess(base_ring.distance(Point(point)), .25)
            self.assertLess(top_roots.distance(Point(point)), .2)

    def test_changed_crane_placement_is_rejected(self):
        self.parts[2]['transform'][4] += 2
        fake = np.zeros((1, 3, 3), dtype='<f4')
        with self.assertRaisesRegex(ValueError, 'unexpected crane placement'):
            forms.build(self.parts, {'wall_0': fake}, object())


if __name__ == '__main__':
    unittest.main()

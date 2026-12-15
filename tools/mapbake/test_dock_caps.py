import unittest

import dock_caps


def part(key, name, outline, *, height):
    return {'key': key, 'name': name, 'outlines': [outline], 'vertical_bounds_m': height}


DOCK = part('8_3/b/140', 'BM_DES_Dock_Roof',
            [(2238.50, 936.23), (2242.91, 937.12), (2244.12, 931.14),
             (2239.78, 930.23), (2238.50, 936.23)], height=[16.62, 16.72])
ROOF = part('8_3/b/162', 'SM_DES_Bootcamp_Warehouse_Roof_Modul_01',
            [(2240.72, 936.25), (2240.92, 936.24), (2240.03, 912.9),
             (2239.69, 912.92), (2240.72, 936.25)], height=[15.27, 17.56])
BEAM = part('8_3/b/216', 'SM_DES_FloorMetalBeam_400_01',
            [(2240.64, 936.58), (2240.62, 936.13), (2241.07, 936.11),
             (2241.09, 936.56), (2240.64, 936.58)], height=[8.71, 12.71])


class DockHintTest(unittest.TestCase):
    def test_surveyed_roof_and_low_beam_are_reported_as_candidates(self):
        hint = dock_caps.coverage_hint('sanhok', DOCK, [ROOF, BEAM])
        self.assertIn('8_3/b/162', hint)
        self.assertIn('overlap', hint)
        self.assertIn('8_3/b/216', hint)
        self.assertIn('3.91', hint)
        self.assertIn('unconfirmed', hint)

    def test_unrelated_map_model_distance_and_height_are_excluded(self):
        self.assertIsNone(dock_caps.coverage_hint('rondo', DOCK, [ROOF]))
        self.assertIsNone(dock_caps.coverage_hint('sanhok', ROOF, [BEAM]))
        far = dict(ROOF, outlines=[[(0, 0), (1, 0), (1, 1), (0, 0)]])
        high = dict(ROOF, vertical_bounds_m=[30, 31])
        unknown = dict(ROOF, name='unrelated')
        self.assertIsNone(dock_caps.coverage_hint('sanhok', DOCK, [far, high, unknown]))

    def test_actual_distant_beam_is_not_evidence(self):
        distant = part('8_3/b/220', BEAM['name'],
                       [(2231.73, 913.31), (2231.71, 912.86),
                        (2232.16, 912.84), (2232.18, 913.29), (2231.73, 913.31)],
                       height=[8.8, 12.8])
        self.assertIsNone(dock_caps.coverage_hint('sanhok', DOCK, [distant]))

    def test_missing_geometry_does_not_fabricate_evidence(self):
        self.assertIsNone(dock_caps.coverage_hint('sanhok', dict(DOCK, outlines=[]), [ROOF]))
        self.assertIsNone(dock_caps.coverage_hint('sanhok', DOCK, [dict(ROOF, outlines=[])]))

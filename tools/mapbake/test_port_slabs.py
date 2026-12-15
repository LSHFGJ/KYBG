import copy
import unittest
from unittest.mock import patch

import numpy as np
from port_slabs import MAIN, WAREHOUSE, _decks, build, matches


def fixture(counts):
    parts = []
    for name, count in counts.items():
        for i in range(count):
            pos = (4300., 7400.)
            if name in ('SM_Baltic_Crane_01_Base', 'SM_Baltic_Crane_01_Top'):
                pos = (4408.51, 7417.81)
            if name == 'SM_Baltic_HS_Warehouse_02':
                pos = ((4204.03, 7373.76), (4252.26, 7372.33))[i]
            x, z = pos
            parts.append(dict(name=name, transform=[0, 1, -1, 0, x, z],
                vertical_bounds_m=[-5.7, .3],
                outlines=[[(x, z), (x, z+5), (x-3, z+5),
                           (x-3, z), (x, z)]]))
    return parts


class PortSlabTests(unittest.TestCase):
    def test_source_family_matching_rejects_unknown_and_other_sites(self):
        for counts in (MAIN, WAREHOUSE):
            parts = fixture(counts)
            self.assertTrue(matches('erangel', parts))
            self.assertFalse(matches('deston', parts))
            self.assertFalse(matches('erangel', parts+[dict(name='unknown')]))
            changed = copy.deepcopy(parts)
            changed[0]['transform'][4] = 3500
            self.assertFalse(matches('erangel', changed))
            self.assertFalse(matches('erangel', parts[:-1]))

    def test_deck_preserves_rotated_footprint_and_source_heights(self):
        one = fixture(MAIN)[12]
        faces = _decks([one])['deck_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        self.assertGreater(len(faces), 0)
        self.assertAlmostEqual(-5.7, faces[:, :, 1].min(), places=5)
        self.assertAlmostEqual(.3, faces[:, :, 1].max(), places=5)
        self.assertAlmostEqual(3, np.ptp(faces[:, :, 0]), places=5)
        self.assertAlmostEqual(5, np.ptp(faces[:, :, 2]), places=5)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0],
                                       faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue((area > 1e-6).all())

    def test_cranes_are_separate_from_regular_and_docks(self):
        parts = fixture(MAIN)
        calls = []
        def engine(group, field):
            calls.append({p['name'] for p in group})
            return {}
        with patch('port_slabs._engine', side_effect=engine):
            result = build(parts, {'wall_0': np.ones((1, 3, 3))}, object())
        self.assertEqual({'SM_Baltic_Crane_01_Base', 'SM_Baltic_Crane_01_Top'}, calls[0])
        self.assertFalse(any(n.startswith('modularRoad_dock_') for n in calls[1]))
        self.assertEqual({'deck_0', 'wall_0'}, set(result))


if __name__ == '__main__':
    unittest.main()

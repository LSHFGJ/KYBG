import unittest

from cranes import crane


class Mesh:
    def __init__(self):
        self.items = []
        self.boxes = []
        self.beams = []

    def beam(self, start, end, width, *, role='wall'):
        assert start != end and width > 0
        self.items.append((start, end))
        self.beams.append((start, end, width))

    def box(self, low, high, *, role='wall'):
        assert all(a < b for a, b in zip(low, high))
        self.items.append((low, high))
        self.boxes.append((low, high))


class CraneTest(unittest.TestCase):
    def test_parts_and_height(self):
        names = ['SM_Tiger_Shipyard_GantrycraneBig_01_Side',
                 'SM_Tiger_Shipyard_GantrycraneBig_01_Top',
                 'SM_Tiger_Shipyard_GantrycraneBig_01_Wheels',
                 'SM_Tiger_Shipyard_GantrycraneBig_Trolley_011',
                 'SM_Tiger_Dock_Crane_01_Base1', 'SM_Tiger_Dock_Crane_01_Top1',
                 'SM_Crane_Arm', 'SM_Crane_Base', 'SM_Crane_Lift', 'SM_Crane_Tower']
        for name in names:
            with self.subTest(name=name):
                mesh = Mesh()
                part = dict(name=name, transform=[.28, 0, 0, .28, 0, 0],
                            local_bounds_m=[-4, -20, 0, 4, 20, 80])
                self.assertTrue(crane(part, mesh))
                self.assertTrue(mesh.items)
                height = max(p[1] for item in mesh.items for p in item)
                self.assertAlmostEqual(22.4 if 'GantrycraneBig' in name else 80, height)

    def test_gantry_real_component_alignment(self):
        transform = [.214, .18, -.18, .214, 0, 0]
        def build(name, bounds):
            mesh = Mesh()
            crane(dict(name='SM_Tiger_Shipyard_GantrycraneBig_'+name,
                       transform=transform, local_bounds_m=bounds), mesh)
            return mesh
        side = build('01_Side', [-2.26, -26.64, -.08, 2.24, 26.55, 81.52])
        self.assertEqual(1.1, side.beams[0][2])
        girder = build('01_Top', [-59.73, -6.41, -7.32, 59.77, 5.26, 6.51])
        trolley = build('Trolley_011', [-8.29, -12.35, 44.13, 8.29, 12.24, 101.22])
        self.assertEqual(1, len(girder.boxes))
        self.assertEqual(2, len(trolley.boxes))
        beam_bottom = 24.11 + girder.boxes[0][0][1]
        beam_top = 24.11 + girder.boxes[0][1][1]
        trolley_bottom = .76 + trolley.boxes[1][0][1]
        trolley_top = .76 + trolley.boxes[1][1][1]
        self.assertLess(trolley_bottom, beam_top)
        self.assertGreater(trolley_top, beam_bottom)
        self.assertTrue(28 < trolley_top < 30)
        self.assertEqual(2, len(trolley.beams))

    def test_arm_is_open_and_runs_along_correct_axis(self):
        for name, bounds, axis in [
            ('SM_Crane_Arm', [-3.15, -16.07, -1.31, 3.87, 52.54, 13.68], 2),
            ('SM_Tiger_Dock_Crane_01_Top1', [-18.12, -3.28, 25.15, 4.94, 3.28, 43.19], 0),
        ]:
            with self.subTest(name=name):
                mesh = Mesh()
                crane(dict(name=name, transform=[1, 0, 0, 1, 0, 0],
                           local_bounds_m=bounds), mesh)
                self.assertFalse(mesh.boxes)
                self.assertGreater(len(mesh.beams), 5)
                self.assertGreater(max(abs(a[axis]-b[axis]) for a, b, _ in mesh.beams), 15)
                self.assertLessEqual(max(w for _, _, w in mesh.beams), .45)

    def test_real_mesh_accepts_primitives(self):
        from forms import Mesh as RealMesh
        part = dict(name='SM_Tiger_Shipyard_GantrycraneBig_01_Side',
                    transform=[.214, .18, -.18, .214, 100, 200],
                    origin_height_m=.35,
                    local_bounds_m=[-2.26, -26.64, -.08, 2.24, 26.55, 81.52])
        mesh = RealMesh(part)
        self.assertTrue(crane(part, mesh))
        faces = mesh.faces('wall_0')
        self.assertGreater(len(faces), 0)
        self.assertGreater(faces[:, :, 1].max(), 22)
        self.assertLess(faces[:, :, 1].max(), 24)

    def test_unknown(self):
        mesh = Mesh()
        self.assertFalse(crane({'name': 'other'}, mesh))
        self.assertEqual([], mesh.items)


if __name__ == '__main__':
    unittest.main()

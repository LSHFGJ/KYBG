import unittest

import numpy as np
from shapely.geometry import Point, Polygon
from shapely.ops import unary_union

import cottage_roofs as roofs
from survey import heights


def fixture():
    parts = []
    rows = [(0., 5, 24.75, .78), (1.92, 4, 25.46, .98),
            (3.72, 5, 26.39, .78), (5.20, 4, 27.61, .98)]
    for x, count, height, scale in rows:
        for i in range(count):
            z = i * (1.91 if count == 5 else 2.40)
            parts.append(part(roofs.MODULE, (x, z, height), scale))
    for x, z, height in [(0, 0, 24.75), (0, 3, 24.75), (.5, 6, 24.94),
                         (1.9, 2, 25.46), (3, 6, 26.02),
                         (4.5, 1, 27.04), (5.2, 6, 27.61)]:
        parts.append(part(roofs.END, (x, z, height), 1.))
    return parts


def part(name, position, scale):
    x, z, height = position
    bounds = [-.81, -2.67, -.02, .81, .22, .12] if name == roofs.MODULE else [-.5, -2.67, -.02, .83, .22, .12]
    # A small notch demonstrates that projected holes are not bridged.
    local = [(-.4, -2.), (.4, -2.), (.4, .1),
             (.1, .1), (.1, -.2), (-.4, -.2)]
    ring = [(x + 1.12 * a, z + scale * b) for a, b in local]
    return {'name': name, 'transform': [1.12, 0., 0., scale, x, z],
            'origin_height_m': height, 'local_bounds_m': bounds, 'outlines': [ring]}


def wing_fixture(size):
    parts = []
    rows = [(0., 4, .98), (1.62, 5, .78), (3.25, 4, .98)]
    if size == 8:
        rows = [(0., 5, .78)]
    for x, count, scale in rows:
        for i in range(count):
            z = i * (1.91 if count == 5 else 2.40)
            parts.append(part(roofs.MODULE, (x, z, 23 + .81*x), scale))
    ends = [(-.6, 1), (-.55, 5), (-.03, 2.6)] if size == 8 else [
        (0., .6), (.8, 2.1), (2.4, .6), (3.2, 5.8)]
    parts.extend(part(roofs.END, (x, z, 23 + .81*x), 1.) for x, z in ends)
    return parts


class CottageTest(unittest.TestCase):
    def test_pieces_preserve_source_projection_and_old_walls(self):
        parts = fixture()
        self.assertTrue(roofs.matches('sanhok', parts))
        wall = np.ones((1, 3, 3), dtype='<f4')
        result = roofs.build(parts, {'wall_0': wall}, None)
        self.assertIs(result['wall_0'], wall)
        faces = result['roof_0']
        self.assertEqual(np.dtype('<f4'), faces.dtype)
        area = np.linalg.norm(np.cross(faces[:, 1]-faces[:, 0], faces[:, 2]-faces[:, 0]), axis=1)
        self.assertTrue(np.all(area > 0))
        projection = unary_union([Polygon(face[:, ::2]) for face in faces])
        source = unary_union([Polygon(p['outlines'][0]) for p in parts])
        self.assertLess(projection.symmetric_difference(source).area, .001)
        self.assertFalse(projection.covers(Point(20, 20)))
        self.assertGreater(np.ptp(faces[:, :, 1]), 2.5)

    def test_rejects_foreign_modified_or_existing_roof(self):
        parts = fixture()
        self.assertFalse(roofs.matches('rondo', parts))
        self.assertFalse(roofs.matches('sanhok', parts + [parts[0]]))
        parts[0]['transform'][4] += 20
        self.assertFalse(roofs.matches('sanhok', parts))
        parts = fixture()
        parts[0]['origin_height_m'] += 3
        self.assertIsNone(roofs.build(parts, {}, None))
        self.assertIsNone(roofs.build(fixture(), {'roof_0': np.ones((1, 3, 3))}, None))
        parts = fixture()
        parts[0]['outlines'][0][0] = (500, 500)
        self.assertIsNone(roofs.build(parts, {}, None))

    def test_wing_groups_remain_separate_and_follow_their_pivots(self):
        for size in (8, 17):
            parts = wing_fixture(size)
            with self.subTest(size=size):
                self.assertTrue(roofs.matches('sanhok', parts))
                result = roofs.build(parts, {}, None)
                self.assertIsNotNone(result)
                source = unary_union([Polygon(p['outlines'][0]) for p in parts])
                faces = result['roof_0']
                projected = unary_union([Polygon(face[:, ::2]) for face in faces])
                self.assertLess(projected.symmetric_difference(source).area, .001)
                parts[-1]['origin_height_m'] += 1
                self.assertIsNone(roofs.build(parts, {}, None))

    def test_rotated_placement(self):
        rotation = np.array([[0., -1.], [1., 0.]])
        parts = fixture()
        for p in parts:
            transform = np.asarray(p['transform'])
            p['transform'] = np.r_[transform[:4].reshape(2, 2) @ rotation,
                                   (transform[4:] @ rotation)[None, :]].ravel().tolist()
            p['outlines'] = [(np.asarray(ring) @ rotation).tolist() for ring in p['outlines']]
        self.assertTrue(roofs.matches('sanhok', parts))
        self.assertIsNotNone(roofs.build(parts, {}, None))

    def test_overlaps_share_one_slope_without_filling_gaps(self):
        parts = fixture()
        parts[18]['origin_height_m'] += .22
        overlap = Polygon(parts[0]['outlines'][0]).intersection(Polygon(parts[18]['outlines'][0]))
        point = np.array(overlap.representative_point().coords)
        faces = roofs.build(parts, {}, None)['roof_0']
        low_faces = faces.copy()
        low_faces[:, :, 1] *= -1
        high = heights(faces, point)[0]
        low = -heights(low_faces, point)[0]
        self.assertLess(high - low, .002)
        polygons = [Polygon(face[:, ::2]) for face in faces]
        projected = unary_union(polygons)
        self.assertAlmostEqual(projected.area, sum(p.area for p in polygons) / 2, delta=.001)
        source = unary_union([Polygon(p['outlines'][0]) for p in parts])
        self.assertLess(projected.symmetric_difference(source).area, .002)
        self.assertFalse(projected.covers(Point(1., -.5)))
        for fold in (1.92, 3.72):
            x = faces[:, :, 0]
            self.assertFalse(np.any((x.min(1) < fold - .002) & (x.max(1) > fold + .002)))


if __name__ == '__main__':
    unittest.main()

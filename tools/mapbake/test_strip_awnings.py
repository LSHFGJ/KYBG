import unittest
import numpy as np
import strip_awnings as awning

class Field:
    def __init__(self, height=104.87): self.height = height
    def sample(self, east, south, *, raw=False): return self.height if raw else 97

class AwningTest(unittest.TestCase):
    def setUp(self):
        self.part = {'name': awning.NAME, 'model': '1lu', 'key': '14_1/b/50',
                     'transform': [1, 0, 0, 1, 100, 200], 'origin_height_m': 100,
                     'local_bounds_m': [-2.11, -3.43, -3, 2.62, 3.39, 4.87],
                     'vertical_bounds_m': [97, 104.87]}

    def test_missing_awning_restored(self):
        result = awning.restore(self.part, {}, Field())
        self.assertEqual({'roof_0', 'wall_0'}, set(result))
        for faces in result.values():
            self.assertEqual(np.dtype('<f4'), faces.dtype)
            self.assertTrue(np.all(np.linalg.norm(np.cross(faces[:,1]-faces[:,0], faces[:,2]-faces[:,0]), axis=1) > 0))
        self.assertEqual(72, len(result['wall_0']))
        roof = result['roof_0']
        walls = result['wall_0']
        for i in range(4):
            post = walls[i*12:(i+1)*12]
            for axis in (0, 2):
                self.assertLess(float(post[:,:,axis].min()), float(roof[:,:,axis].max()))
                self.assertGreater(float(post[:,:,axis].max()), float(roof[:,:,axis].min()))
            self.assertAlmostEqual(104.72, float(post[:,:,1].max()), delta=.01)
        for j, frame in enumerate((walls[48:60], walls[60:72])):
            self.assertAlmostEqual(103., float(frame[:,:,1].max()), delta=.01)
            self.assertGreater(float(np.ptp(frame[:,:,0])), 3.)
            for i in (j, j+2):
                post = walls[i*12:(i+1)*12]
                for axis in (0, 2):
                    self.assertLess(float(post[:,:,axis].min()), float(frame[:,:,axis].max()))
                    self.assertGreater(float(post[:,:,axis].max()), float(frame[:,:,axis].min()))
    def test_central_passage_stays_open(self):
        walls = awning.restore(self.part, {}, Field())['wall_0']
        for face in walls:
            lo, hi = face.min(axis=0), face.max(axis=0)
            self.assertFalse(lo[0] < 101 and hi[0] > 99 and
                             lo[2] < 202 and hi[2] > 198 and
                             lo[1] < 102.5 and hi[1] > 100.1)

    def test_ambiguous_and_covered_untouched(self):
        self.assertIsNone(awning.restore(self.part, {}, Field(101)))
        self.assertIsNone(awning.restore(dict(self.part, name='unknown'), {}, Field()))
        self.assertIsNone(awning.restore(dict(self.part, transform=[0]*6), {}, Field()))
        roof = np.array([[[99,104.87,199],[101,104.87,199],[100,104.87,201]]])
        self.assertIsNone(awning.restore(self.part, {'roof_0':roof}, Field()))

    def test_post_and_frame_collisions_and_unreachable_ground(self):
        post = np.array([[[98.2,100,197.2],[98.2,102,197.2],[98.2,102,197.3]]])
        frame = np.array([[[100,102.9,202.8],[100,103.1,202.8],[100.2,103.,202.9]]])
        self.assertIsNone(awning.restore(self.part, {'wall_0': post}, Field()))
        self.assertIsNone(awning.restore(self.part, {'wall_0': frame}, Field()))
        class LowGround(Field):
            def sample(self, east, south, *, raw=False):
                return 104.87 if raw else 96
        self.assertIsNone(awning.restore(self.part, {}, LowGround()))

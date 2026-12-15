import unittest

import numpy as np

import bay_bridge as bay
from forms import prism
from shapely.geometry import Polygon
from survey import heights


class Estuary:
    def sample(self, east, south, *, raw=False):
        if raw:
            return 5.2
        x = (np.array([east, south])-bay.ORIGIN) @ bay.FRAME[0]
        return 2.4 if x < 0 else 2.3


def part(name, x, lateral=0., *, sign=1, stretch=1.):
    point = bay.ORIGIN+np.array([x, lateral]) @ bay.FRAME
    basis = np.diag([stretch, 1]) @ bay.FRAME * sign
    return dict(name=name, origin_height_m=5.1, local_bounds_m=bay.BOUNDS[name],
                transform=[*basis.ravel(), *point])


def roadside(sign, x, *, count, stretch):
    # Four runs on each side, separated by gaps at the towers and central bay.
    row = [part(bay.START, x, sign*10, sign=sign)]
    for i in range(count):
        row.append(part(bay.MID, x+sign*i*3*stretch, sign*10, sign=sign, stretch=stretch))
    row.append(part(bay.FINISH, x+sign*count*3*stretch, sign*10, sign=sign))
    return row


def parts():
    result = []
    for sign, origin in ((1, 0.), (-1, bay.LENGTH)):
        result.append(part(bay.EDGE, origin, sign=sign))
        result.append(part(bay.END, origin, sign=-sign))
        for i in range(4):
            result.append(part(bay.SPAN, origin+sign*(10+40*i), sign=sign))
        for x, count, stretch in ((14.75, 21, 1.012), (104.4, 22, 1.045),
                                  (189.55, 16, 1.018), (264.2, 20, 1.042)):
            start = x if sign == 1 else x+count*3*stretch
            result.extend(roadside(sign, start, count=count, stretch=stretch))
    return result


def probes(along, lateral):
    local = np.column_stack([along, np.full(len(along), lateral)])
    return local @ bay.FRAME + bay.ORIGIN


class BayTests(unittest.TestCase):
    def test_both_banks_and_existing_angled_spline_remain_continuous(self):
        shape = Polygon(bay.SPLINE)
        existing = prism(shape, bottom=4.82, top=5.2)
        layers = bay.build(parts(), Estuary())
        road = layers["deck_0"]
        full = np.concatenate([road, existing])
        along = np.arange(-36.1, bay.LENGTH+36.1, .1)
        for z in (-7., 0., 7.):
            points = probes(along, z)
            profile = heights(full, points)
            self.assertTrue(np.isfinite(profile).all())
            self.assertLess(abs(np.diff(profile)).max(), .04)
            self.assertAlmostEqual(profile[0], 2.4, delta=.02)
            self.assertAlmostEqual(profile[-1], 2.3, delta=.02)
            self.assertAlmostEqual(profile[1300], 5.22, delta=.01)
            self.assertFalse(np.isfinite(heights(road, probes([326, 338, 348], z))).any())
            self.assertFalse(np.any(heights(layers["wall_0"], points) > 5.22))
        for faces in layers.values():
            a, b, c = faces.transpose(1, 0, 2)
            self.assertTrue((np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0.).all())

    def test_keep_walkway_breaks_on_both_sides(self):
        layers = bay.build(parts(), Estuary())
        for side in (-10., 10.):
            top = heights(layers["deck_0"], probes([60., 90., 126., 181., 200., 252., 300.], side))
            self.assertEqual(list(top > 5.26), [True, False, True, False, True, False, True])

    def test_curb_and_rail_end_before_the_cross_street(self):
        layers = bay.build(parts(), Estuary())
        for side in (-1., 1.):
            for layer, offset in (("deck_0", 10.), ("wall_0", 11.4)):
                z = side * offset
                start, _ = bay._cross_section(z)
                ends = heights(layers[layer], probes([start-.1, start+.1, 327.5, 329.], z))
                self.assertGreater(ends[0], bay.SPLINE_TOP)
                self.assertFalse(np.any(ends[1:] > bay.SPLINE_TOP))

    def test_reject_mixed_shifted_or_unverified_groups(self):
        group = parts()
        self.assertTrue(bay.matches(group))
        self.assertFalse(bay.matches(group[:-1]))
        self.assertFalse(bay.matches([*group, group[0]]))
        group[-1]["transform"][4] += 8.
        self.assertFalse(bay.matches(group))
        group = parts()
        group[3]["origin_height_m"] += .9
        self.assertFalse(bay.build(group, Estuary()))

        class Changed:
            def sample(self, east, south, *, raw=False):
                return 4.0 if raw else -.5

        self.assertFalse(bay.build(parts(), Changed()))

    def test_absence_of_the_adjoining_spline_blocks_the_repair(self):
        existing = prism(Polygon(bay.SPLINE), bottom=4.82, top=5.2)
        self.assertTrue(bay.crosses(existing))
        self.assertFalse(bay.crosses(existing+[0., 2., 0.]))
        self.assertFalse(bay.crosses(existing[:0]))

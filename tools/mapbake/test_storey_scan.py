"""A broad extra slab in a capped building must be visible to the survey."""
from types import SimpleNamespace
import unittest

import numpy as np

from highpoints import SurfaceScan
from storey_scan import inspect_plates


def fixture(*heights):
    shape = (12, 20)
    field = SimpleNamespace(origin=(-8., -4.), step=2., surface=np.zeros(shape))
    path = "M0 0H20V12H0Z M8 4V8H12V4Z"
    cuts = [{"z": h} for h in heights]
    models = {"id": dict(name="Storage", kind="building", bbox=[0, 0, -2, 20, 12, 11],
                         outline=path, roof=[[path, .8]], floors=cuts)}
    row = ["id", -1., 0., 0., 1., 20, 0, -10]
    jobs = {"0_1": dict(instances=[("owner", row)])}
    snapshot = SimpleNamespace(models=models, jobs=jobs, field=field)
    return snapshot, SurfaceScan(field)


def slab(top, left=0, right=20):
    # Include both sides, duplicate faces and an almost coincident edge.
    pts = [[(left, y, 0), (left, y, 12), (right, y, 12), (right, y, 0)]
           for y in (top, top-.22)]
    return np.array(pts, dtype="<f4")[:, [0, 1, 2, 2, 3, 0]].reshape(-1, 3, 3)


class PlateAudit(unittest.TestCase):
    def test_detached_indoor_cut_explains_the_floor_but_not_a_shelter_above_it(self):
        snap, scan = fixture(-1.9)
        body = snap.models['id']
        body['name'] = 'City_Warehouse_04'
        snap.models['inside'] = dict(body, name='City_Warehouse_04_Indoor', floors=[{'z': .4}])
        inside = ['inside', -1., 0., 0., 1., 20, 0, -10]
        job = snap.jobs['0_1']
        job['instances'].append(('interior', inside))
        job['families'] = [['owner'], ['interior']]
        scan.add({'slab_-1': slab(-11.9), 'slab_0': slab(-9.56), 'slab_1': slab(-7.18)})
        result = inspect_plates(snap, scan)
        lead = next(r for r in result['leads'] if r['uid'] == 'owner')
        self.assertEqual([-7.18], lead['unmatched_m'])
        self.assertEqual([-11.9, -9.6], lead['cuts_m'])

    def test_neighbouring_or_misaligned_interior_cannot_clear_a_floor_warning(self):
        snap, scan = fixture(-1.9)
        body = snap.models['id']
        body['name'] = 'City_Warehouse_04'
        indoor = dict(body, name='City_Warehouse_04_Indoor', floors=[{'z': .4}])
        snap.models['inside'] = indoor
        inside = ['inside', -1., 0., 0., 1., 20, 0, -10]
        snap.jobs['0_1']['instances'].append(('interior', inside))
        scan.add({'slab_-1': slab(-11.9), 'slab_0': slab(-9.56)})
        def warnings():
            return [r['uid'] for r in inspect_plates(snap, scan)['leads']
                    if r['uid'] == 'owner' and r['status'] == 'review']
        self.assertEqual([], warnings())
        for axis in (1, 5, 7):
            inside[axis] += .25
            self.assertEqual(['owner'], warnings())
            inside[axis] -= .25
        for name in ('City_Warehouse_04_Gate', 'City_Warehouse_02_New_Indoor'):
            indoor['name'] = name
            self.assertEqual(['owner'], warnings())
        indoor['name'] = 'City_Warehouse_04_Indoor'
        scan.add({'slab_0': slab(-9.15)})
        self.assertEqual(['owner'], warnings())

    def test_thick_closed_plate_counts_once_for_both_windings_of_single_sheets(self):
        snapshot, grid = fixture(0, 4)
        bottom = slab(-7)[:2, ::-1]
        top = slab(-6)[:2]
        # A vertical edge at each corner distinguishes the underside from a separate sheet.
        from forms import Mesh
        mesh = Mesh({"transform": [1, 0, 0, 1, 0, 0], "origin_height_m": 0})
        mesh.box((0, -7, 0), (20, -6, 12), role="slab")
        solid = mesh.faces("slab_0")
        grid.add({"slab_0": slab(-10), "slab_1": solid})
        self.assertFalse(inspect_plates(snapshot, grid)["leads"])
        for lower in (bottom, bottom[:, ::-1]):
            snap, grid = fixture(0, 4)
            grid.add({"slab_0": slab(-10), "slab_1": np.concatenate([top, lower])})
            self.assertEqual([-7.], inspect_plates(snap, grid)["leads"][0]["unmatched_m"])

    def test_aligned_floor_pieces_can_explain_a_real_second_storey(self):
        snapshot, grid = fixture(0)
        upper = dict(snapshot.models["id"], name="Storage_2F", kind="structure", floors=[{"z": 4}])
        snapshot.models["upper"] = upper
        job = snapshot.jobs["0_1"]
        row = ["upper", -1., 0., 0., 1., 20.01, 0, -10]
        job["instances"].append(("level", row))
        job["families"] = [["owner", "level"]]
        grid.add({"slab_0": slab(-10), "slab_1": slab(-6)})
        self.assertEqual([], inspect_plates(snapshot, grid)["leads"])
        # A shelf, neighbouring house or a different family cannot explain this floor.
        upper.update(name="Storage_Shelf")
        self.assertEqual(1, len(inspect_plates(snapshot, grid)["leads"]))
        upper.update(name="Storage_2F")
        row[5] = 22
        self.assertEqual(1, len(inspect_plates(snapshot, grid)["leads"]))
        row[5] = 20
        job["families"] = [["owner"], ["level"]]
        self.assertEqual(1, len(inspect_plates(snapshot, grid)["leads"]))

    def test_explained_storeys_do_not_mask_an_unrelated_plate(self):
        snapshot, grid = fixture(0)
        snapshot.models["other"] = dict(snapshot.models["id"], name="Storage_Upper",
                                        floors=[{"z": 3}, {"z": 6}, {"z": 9}])
        job = snapshot.jobs["0_1"]
        job["instances"].append(("upper", ["other", -1., 0., 0., 1., 20., 0, -10]))
        job["families"] = [["owner", "upper"]]
        grid.add({"slab_0": slab(-10), "slab_1": slab(-7), "slab_2": slab(-5.5)})
        lead = inspect_plates(snapshot, grid)["leads"][0]
        self.assertEqual([-5.5], lead["unmatched_m"])
        self.assertEqual([-10., -7., -4., -1.], lead["cuts_m"])

    def test_finds_an_extra_plate_under_a_good_roof_across_owners(self):
        snapshot, grid = fixture(0, 8)
        grid.add({"slab_-1": slab(-10), "slab_0": slab(-6, right=10), "roof_1": slab(1)})
        grid.add({"slab_0": slab(-6, left=10), "slab_1": slab(-2)})
        result = inspect_plates(snapshot, grid)
        self.assertEqual(1, result["checked"])
        lead, = result["leads"]
        self.assertEqual(("owner", "0_1", "floor coverage"),
                         (lead["uid"], lead["tile"], lead["kind"]))
        self.assertEqual([-10., -6., -2.], lead["plates_m"])
        self.assertEqual([-10., -2.], lead["cuts_m"])
        self.assertEqual([-6.], lead["unmatched_m"])
        self.assertEqual(224, lead["area_m2"])
        self.assertEqual("review", lead["status"])

    def test_unmatched_foundation_alone_is_context_not_an_indoor_floor(self):
        snapshot, grid = fixture(0, 4)
        grid.add({"slab_-1": slab(-12), "slab_0": slab(-10), "slab_1": slab(-6)})
        lead, = inspect_plates(snapshot, grid)["leads"]
        self.assertEqual("context", lead["status"])
        self.assertEqual([-12], lead["unmatched_m"])
        self.assertIn("foundation", lead["reason"])

    def test_inclined_ramp_does_not_generate_a_level(self):
        snapshot, grid = fixture(0)
        ramp = slab(-6)
        ramp[:, :, 1] += ramp[:, :, 0] / 4
        grid.add({"slab_0": slab(-10), "slab_1": ramp})
        self.assertFalse(inspect_plates(snapshot, grid)["leads"])

    def test_does_not_count_small_mezzanines_or_duplicate_surfaces(self):
        snapshot, grid = fixture(0, 8)
        grid.add({"slab_1": slab(-2), "slab_0": slab(-10)})
        grid.add({"slab_5": slab(-6, right=8), "slab_7": slab(-9.98),
                  "deck_0": slab(-6), "wall_1": slab(-5), "slab_3": slab(4)})
        self.assertEqual([], inspect_plates(snapshot, grid)["leads"])

    def test_permits_cut_and_door_offsets_and_excludes_neighbouring_storeys(self):
        snapshot, grid = fixture(0, 4, 8)
        grid.add({"slab_0": slab(-9.7), "slab_1": slab(-6.6), "slab_2": slab(-2.1),
                  "slab_-2": slab(-14), "slab_4": slab(.9)})
        self.assertEqual([], inspect_plates(snapshot, grid)["leads"])

    def test_neither_missing_cuts_nor_an_empty_mesh_invent_a_storey(self):
        snapshot, grid = fixture()
        grid.add({"slab_0": slab(-10), "slab_1": slab(-6)})
        self.assertEqual(0, inspect_plates(snapshot, grid)["checked"])
        snapshot, grid = fixture(0)
        self.assertEqual([], inspect_plates(snapshot, grid)["leads"])

from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np
from shapely.geometry import Polygon

import bay_bridge as bay
from forms import prism
from survey import heights
from test_bay_bridge import Estuary, parts
import urban_spans as urban


class UrbanTests(unittest.TestCase):
    def test_confirm_requires_the_side_road_in_both_views(self):
        snapshot = SimpleNamespace(detail=lambda key: key)
        existing = prism(Polygon(bay.SPLINE), bottom=4.82, top=5.2)
        city = {"City_27_24": existing}
        changes = {"27_23": [{"kind": "urban_span"}]}
        with patch.object(urban, "read_mesh", return_value={"deck_0": existing}):
            urban.confirm(snapshot, changes, city)
            with self.assertRaisesRegex(ValueError, "intersection"):
                urban.confirm(snapshot, changes, {})
        with patch.object(urban, "read_mesh", return_value={}):
            with self.assertRaisesRegex(ValueError, "intersection"):
                urban.confirm(snapshot, changes, city)
        urban.confirm(snapshot, {}, {})

    def test_no_bridge_without_the_other_53_pieces(self):
        self.assertFalse(urban.matches("rondo", parts()))
        self.assertFalse(urban.matches("taego", parts()))
        self.assertIsNone(urban.build(parts(), {"slab_0": []}, Estuary()))

    @unittest.skipUnless(Path("target/atlas-input/rondo/jobs.pack").is_file(),
                         "requires the local Rondo survey")
    def test_real_cross_tile_family_preserves_its_shores_and_breaks_up_the_cap(self):
        from snapshot import Snapshot
        from engine.normalize import instance_record
        snapshot = Snapshot(Path("target/atlas-input/rondo"), Path("target/atlas-glb/rondo"))
        raw = snapshot.jobs["27_23"]
        rows = dict(raw["instances"])
        family = next(g for g in raw["families"] if len(g) == 239)
        survey = [instance_record(rows[u], snapshot.models[rows[u][0]], key=u) for u in family]
        self.assertTrue(urban.matches("rondo", survey))
        self.assertFalse(urban.matches("rondo", survey[:-1]))
        layers = urban.build(survey, {"slab_0": []}, snapshot.field)
        self.assertFalse(any(k.startswith("slab_") for k in layers))
        for faces in layers.values():
            a, b, c = faces.transpose(1, 0, 2)
            self.assertTrue(np.all(np.linalg.norm(np.cross(b-a, c-a), axis=1) > 0))
        cross = urban.read_mesh(snapshot.detail("27_24"))["deck_0"]
        deck = np.concatenate([layers["deck_0"], cross])
        probes = bay.ORIGIN + np.arange(0., bay.LENGTH, .25)[:, None] * bay.FRAME[0]
        self.assertLess(max(abs(heights(deck, probes)-5.22)), .03)
        self.assertFalse(np.isfinite(heights(layers["roof_0"], probes)).any())
        for p in survey:
            if p["name"] == "SM_NE_River_Wall_01":
                ring = Polygon(p["outlines"][0])
                inside = np.array(ring.centroid.coords)
                self.assertGreaterEqual(heights(deck, inside)[0], p["vertical_bounds_m"][1]-.02)

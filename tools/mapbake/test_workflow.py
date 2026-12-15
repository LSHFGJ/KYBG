from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest

from atlas import checkpoint
from publish import verify_sources
from review import _rows, render_index


class WorkflowTests(unittest.TestCase):
    def test_never_mix_checkpoint_versions(self):
        with TemporaryDirectory() as root:
            base = Path(root)
            one = base / "haven-a" / "native"
            one.mkdir(parents=True)
            (one / "prepass.json").touch()
            self.assertEqual(one, checkpoint(base, "haven"))
            two = base / "haven-b" / "native"
            two.mkdir(parents=True)
            (two / "prepass.json").touch()
            with self.assertRaises(ValueError):
                checkpoint(base, "haven")

    def test_incomplete_or_stale_input_pack_fails(self):
        snap = SimpleNamespace(slug="haven", tiles={"1_1": {"sha256": "abc"}})
        with self.assertRaises(ValueError):
            verify_sources(snap, {})
        with self.assertRaises(ValueError):
            verify_sources(snap, {"haven/1_1.ktile": {"slug": "haven", "source_sha256": "xyz"}})

    def test_each_changed_site_has_a_local_page(self):
        note = dict(kind="gable", center_m=[20.3, 30.1], models=["hall"], uid="b/0",
                    bounds_m=[1, 2, 3, 4, 5, 6], before={"slabs": []},
                    after={"slabs": [], "deck_area_m2": 0})
        rows, pages = _rows("rondo", {"7_8": [note] * 13})
        self.assertEqual(13, len({row["comparison"] for row in rows}))
        for row in rows:
            path, anchor = row["comparison"].split("#")
            self.assertEqual("7_8", pages[path.removeprefix("rondo/")][int(anchor)].owner)

    def test_coverage_injection_cannot_close_the_script(self):
        with TemporaryDirectory() as root:
            render_index(Path(root), [{"x": "</script><img>"}])
            content = (Path(root) / "coverage.html").read_text()
            self.assertNotIn("</script><img>", content)
            self.assertNotIn("__COVERAGE__", content)

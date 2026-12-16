"""Storage reservations cover WSL hosts, concurrent workers and the final manifest."""
import multiprocessing
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from bake import write_json
import output_budget as storage


def write_tile(path):
    storage.write_bytes(path, b"x")


class OutputBudgetTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.free = {self.root: 100 * storage.GIB}
        self.enterContext(patch.object(storage, "free_bytes", side_effect=self.free.get))
        self.enterContext(patch.object(storage, "host_volume", return_value=None))
        self.options = SimpleNamespace(out=self.root / "bake", max_write_gib=1, min_free_gib=25)

    def test_host_shortage_blocks_an_empty_destination(self):
        host = Path("/mnt/d")
        self.free[host] = 25 * storage.GIB
        with patch.object(storage, "host_volume", return_value=host):
            with self.assertRaisesRegex(OSError, "mnt/d"):
                with storage.limits(self.options):
                    self.options.out.mkdir()
        self.assertFalse(self.options.out.exists())

    def test_reading_host_drive_handles_extended_paths_and_missing_distro(self):
        paths = {"Ubuntu-22.04": r"\\?\D:\Linux\Distro", "Ubuntu": "C:/Distros/Other"}
        self.assertEqual("d", storage.host_drive(paths, "Ubuntu-22.04"))
        self.assertEqual("c", storage.host_drive(paths, "Ubuntu"))
        with self.assertRaisesRegex(OSError, "host-volume"):
            storage.host_drive(paths, "Other")

    def test_writes_recheck_free_space_before_truncating(self):
        path = self.root / "tile.glb"
        path.write_bytes(b"old")
        with storage.limits(self.options):
            self.free[self.root] = 25 * storage.GIB + 2
            with self.assertRaises(OSError):
                storage.write_bytes(path, b"new")
        self.assertEqual(b"old", path.read_bytes())

    def test_forked_parent_and_worker_share_one_cap(self):
        self.options.max_write_gib = storage.BLOCK / storage.GIB
        tile = self.root / "only"
        with storage.limits(self.options):
            worker = multiprocessing.get_context("fork").Process(target=write_tile, args=(tile,))
            worker.start()
            worker.join(timeout=10)
            self.assertEqual(0, worker.exitcode)
            with self.assertRaisesRegex(OSError, "budget"):
                storage.copyfile(tile, self.root / "copy")
        self.assertFalse((self.root / "copy").exists())

    def test_reservations_include_unfinished_parallel_writes(self):
        with storage.limits(self.options) as budget:
            self.free[self.root] = 25 * storage.GIB + storage.BLOCK
            with budget.reserve(1):
                with self.assertRaises(OSError):
                    write_tile(self.root / "next")
        self.assertFalse((self.root / "next").exists())

    def test_failed_or_duplicate_manifest_is_never_published(self):
        target = self.root / "packing.json"
        with storage.limits(self.options):
            with patch.object(storage.os, "link", side_effect=OSError("failure")):
                with self.assertRaisesRegex(OSError, "failure"):
                    write_json(target, {"tiles": []})
            self.assertFalse(target.exists())
            write_json(target, {"tiles": []})
            original = target.read_bytes()
            with self.assertRaises(FileExistsError):
                write_json(target, {"tiles": [{}]})
        self.assertEqual(original, target.read_bytes())
        self.assertEqual([target], list(self.root.iterdir()))

    def test_budget_and_reserve_must_be_positive_and_finite(self):
        for key in ("max_write_gib", "min_free_gib"):
            for number in (-1, 0, float("nan"), float("inf")):
                options = SimpleNamespace(**(vars(self.options) | {key: number}))
                with self.assertRaises(ValueError), storage.limits(options):
                    self.fail("invalid budget accepted")

    @unittest.skipUnless(sys.platform == "linux", "Linux abstract address")
    def test_independent_runs_cannot_share_the_same_space(self):
        with storage.single_run():
            with self.assertRaisesRegex(OSError, "already running"):
                with storage.limits(self.options):
                    self.fail("second run accepted")
        with storage.limits(self.options):
            pass


class WslMountTests(unittest.TestCase):
    @patch.object(storage.platform, "release", return_value="Linux-microsoft-WSL2")
    def test_unidentified_second_virtual_disk_requires_a_backing_drive(self, _release):
        root = unittest.mock.Mock()
        root.stat.return_value.st_dev = -1
        with patch.object(storage.subprocess, "check_output", return_value="ext2/ext3\n"):
            with self.assertRaisesRegex(OSError, "host-volume"):
                storage.host_volume(root, None)

"""One cumulative output limit for a bake, inherited by its POSIX fork workers."""
from contextlib import contextmanager, nullcontext
import errno
import json
import math
import multiprocessing
import os
from pathlib import Path, PureWindowsPath
import platform
import re
import shutil
import socket
import subprocess
import sys
import tempfile

GIB = 1 << 30
BLOCK = 4096
METADATA_MARGIN = 32 << 20
DEFAULT_LIMIT = 12
DEFAULT_RESERVE = 25
WSL_RESERVE = 64
_active = None


def add_arguments(parser):
    parser.add_argument("--max-write-gib", type=float, default=DEFAULT_LIMIT,
                        help="maximum cumulative output per run, including rewrites (default 12 GiB)")
    parser.add_argument("--min-free-gib", type=float,
                        help="space to keep free (default 25 GiB, 64 GiB on WSL virtual disks)")
    parser.add_argument("--host-volume", type=Path,
                        help="mounted volume containing the WSL virtual disk if detection is unavailable")


def host_drive(paths, distro):
    match = re.match(r"^(?:\\\\\?\\)?([a-zA-Z]):[\\/]", paths.get(distro, ""))
    if not match:
        raise OSError("unknown WSL backing drive, supply --host-volume")
    return match[1].lower()


def wsl_mount(drive):
    path = subprocess.check_output(["wslpath", "-u", drive + ":\\"], text=True, timeout=10)
    return Path(path.strip())


def detect_host():
    # No project data or command-line input is interpolated into this read-only query.
    query = r"""
    [Console]::OutputEncoding = [System.Text.Encoding]::UTF8
    $roots = @{}
    Get-ChildItem HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss |
        Get-ItemProperty | ForEach-Object { $roots[$_.DistributionName] = $_.BasePath }
    ConvertTo-Json -InputObject $roots -Compress
    """
    try:
        unc = subprocess.check_output(["wslpath", "-w", "/"], text=True, timeout=10)
        distro = PureWindowsPath(unc.strip()).drive.split("\\")[-1]
        ps = wsl_mount("C") / "Windows/System32/WindowsPowerShell/v1.0/powershell.exe"
        raw = subprocess.check_output([ps, "-NoProfile", "-NonInteractive", "-Command", query],
                                      encoding="utf-8-sig", timeout=15)
        drive = host_drive(json.loads(raw), distro)
        return wsl_mount(drive)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        raise OSError("cannot resolve WSL disk, supply --host-volume") from error


def host_volume(root, override):
    if override is None:
        if "microsoft" not in platform.release().lower():
            return None
        if root.stat().st_dev != Path("/").stat().st_dev:
            kind = subprocess.check_output(["stat", "-f", "-c", "%T", "--", root], text=True)
            if kind.strip() in {"v9fs", "drvfs", "tmpfs"}:
                return None
            raise OSError(f"unidentified WSL mount at {root}, supply --host-volume")
        override = detect_host()
    host = override.resolve(strict=True)
    if not host.is_mount() or host.stat().st_dev == root.stat().st_dev:
        raise OSError(f"expected a separate mounted backing volume at {host}")
    return host


def byte_count(gib):
    value = gib * GIB
    if not math.isfinite(value) or not 1 <= value < (1 << 63):
        raise ValueError("disk limits must be positive finite GiB values")
    return int(value)


def free_bytes(volume):
    return shutil.disk_usage(volume).free - METADATA_MARGIN


class Budget:
    def __init__(self, options):
        root = options.out.resolve()
        while not root.exists():
            root = root.parent
        host = host_volume(root, getattr(options, "host_volume", None))
        self.volumes = [root, host] if host else [root]
        floor = getattr(options, "min_free_gib", None)
        self.floor = byte_count(floor if floor is not None else WSL_RESERVE if host else DEFAULT_RESERVE)
        self.cap = byte_count(getattr(options, "max_write_gib", DEFAULT_LIMIT))
        # Account for all workers, even while the host has not observed VHD growth.
        self.usage = multiprocessing.Array("q", [0, 0])
        self.check(BLOCK)
        self.cap = min(self.cap, *(free_bytes(p) - self.floor for p in self.volumes))

    def check(self, amount):
        used, pending = self.usage[:]
        if used + amount > self.cap:
            raise OSError(f"map output would exceed the {self.cap / GIB:.2f} GiB write budget")
        for path in self.volumes:
            if free_bytes(path) < self.floor + pending + amount:
                raise OSError(f"map output would breach the {self.floor / GIB:.2f} GiB reserve on {path}")

    @contextmanager
    def reserve(self, length):
        amount = ((max(length, 1) + BLOCK - 1) // BLOCK) * BLOCK
        with self.usage.get_lock():
            self.check(amount)
            self.usage[0] += amount
            self.usage[1] += amount
        try:
            yield
        finally:
            with self.usage.get_lock():
                self.usage[1] -= amount


@contextmanager
def single_run():
    # An abstract Unix address is local to this Linux instance and persists
    # only until the bake and its fork workers exit. No lock file is needed.
    if sys.platform != "linux":
        yield
        return
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as lock:
        try:
            lock.bind(f"\0kybg-mapbake-{os.getuid()}")
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            raise OSError("a map bake is already running") from error
        yield


@contextmanager
def limits(options):
    global _active
    if _active is not None:
        yield _active
        return
    with single_run():
        _active = Budget(options)
        try:
            yield _active
        finally:
            _active = None


def reservation(size):
    return _active.reserve(size) if _active else nullcontext()


def write_bytes(path, data, *, exclusive=False):
    with reservation(len(data)):
        with path.open("xb" if exclusive else "wb") as output:
            output.write(data)


def write_text(path, text):
    write_bytes(path, text.encode("utf-8"), exclusive=True)


def copyfile(source, target):
    with reservation(source.stat().st_size):
        shutil.copyfile(source, target)


def publish_manifest(path, data):
    # The viewer selects a pack by the existence of this file. Publish only a
    # complete, flushed manifest and never overwrite one from another bake.
    with reservation(len(data)):
        with tempfile.NamedTemporaryFile(dir=path.parent) as temp:
            temp.write(data)
            temp.flush()
            os.fsync(temp.fileno())
            os.link(temp.name, path)

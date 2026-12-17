"""Identify the rescue stick. Disk checks and repairs stop when that identity is unknown."""

from __future__ import annotations

import ctypes
import json
import os
import re
from dataclasses import dataclass
from pathlib import Path

from rescue_agent.devices import is_protected, parent_disk

WHOLE = re.compile(r"^(sd[a-z]+|vd[a-z]+|nvme\d+n\d+|mmcblk\d+)$")
RAW_NODE = re.compile(
    r"^/dev/(sd[a-z]+\d*|vd[a-z]+\d*|nvme\d+n\d+(p\d+)?|mmcblk\d+(p\d+)?)$"
)
FS_UUID = re.compile(
    r"^(?:[0-9a-f]{4}-[0-9a-f]{4}|[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})$"
)

PS_DISK_MAP = (
    "$rows = @(Get-CimInstance Win32_LogicalDiskToPartition | ForEach-Object { "
    "$letter = [string]$_.Dependent.DeviceID; "
    "$part = [string]$_.Antecedent.DeviceID; "
    "$disk = $null; "
    "if ($part -match 'Disk #(\\d+)') { $disk = [int]$Matches[1] }; "
    "[pscustomobject]@{letter=$letter; disk=$disk} }); "
    "@($rows) | ConvertTo-Json -Compress"
)


@dataclass(frozen=True)
class StickGuard:
    confident: bool
    names: frozenset[str]
    detail: str

    def blocks(self, device: str) -> str | None:
        if not self.confident or not self.names:
            detail = self.detail or "The stick disk could not be resolved."
            return (
                "The rescue stick could not be identified, so disk checks and repairs are refused. "
                + detail
            )
        if is_protected(device, set(self.names)):
            return (
                f"{device} is the rescue drive or another protected disk. "
                "It will not be checked or repaired."
            )
        return None


def guard_from_windows_map(rows: list[dict], stick_letter: str) -> StickGuard:
    """Protect every letter on the same physical disk as the stick."""
    letter = _letter(stick_letter)
    if letter is None:
        return StickGuard(False, frozenset(), "The stick path has no drive letter.")
    parsed: list[tuple[str, int]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = _letter(str(row.get("letter") or ""))
        disk = _disk_index(row.get("disk"))
        if name is None or disk is None:
            continue
        parsed.append((name, disk))
    disks = {disk for name, disk in parsed if name == letter}
    if len(disks) != 1:
        return StickGuard(
            False,
            frozenset(),
            f"Drive {letter} could not be tied to one physical disk.",
        )
    disk = next(iter(disks))
    names = {name for name, item_disk in parsed if item_disk == disk}
    names.add(letter)
    names.add(f"PhysicalDrive{disk}")
    return StickGuard(True, frozenset(names), f"Protected physical disk {disk}.")


def guard_from_linux(source: str, pkname: str | None) -> StickGuard:
    """Accept only a raw sd, vd, nvme, or mmc node. Overlay and mapper fail closed."""
    text = (source or "").strip()
    node = text.splitlines()[0].strip() if text else ""
    pk = (pkname or "").strip()
    pk = pk.splitlines()[0].strip() if pk else ""
    if not node:
        return StickGuard(False, frozenset(), "findmnt did not name the stick device.")
    lowered = node.lower()
    if lowered in {"overlay", "tmpfs", "devtmpfs"} or lowered.startswith("overlay"):
        return StickGuard(False, frozenset(), f"The stick path is {node}, which is not a physical disk.")
    if "/mapper/" in node or node.startswith("/dev/dm-") or node.startswith("/dev/loop"):
        return StickGuard(False, frozenset(), f"The stick path is {node}, which is not a raw disk node.")
    if node.startswith("/dev/disk/"):
        return StickGuard(False, frozenset(), "The stick path is a symlink that was not resolved to a disk.")
    from_node = _parent_from_node(node)
    from_pk = _parent_from_pkname(pk) if pk else None
    if pk and from_pk is None:
        return StickGuard(False, frozenset(), f"lsblk did not return a whole-disk name for {node}.")
    if from_pk and from_node and from_pk != from_node:
        return StickGuard(False, frozenset(), f"{node} and {pk} do not name the same disk.")
    parent = from_pk or from_node
    if parent is None:
        return StickGuard(False, frozenset(), f"Could not resolve {node} to a whole disk.")
    return StickGuard(True, frozenset({parent, node}), f"Protected {parent}.")


def stick_guard(root: Path, runner=None, host: str | None = None) -> StickGuard:
    from rescue_agent.tools_pc import host_kind

    kind = host or host_kind()
    if runner is None:
        from rescue_agent.proc import run_allowed

        runner = run_allowed
    if kind == "mac":
        return StickGuard(
            False,
            frozenset(),
            "The macOS launcher does not identify a stick disk. Disk checks and repairs are refused.",
        )
    if kind == "windows":
        guard = _windows_guard(root, runner)
    elif kind == "linux":
        guard = _linux_guard(root, runner)
    else:
        guard = StickGuard(False, frozenset(), "This host is not supported for disk checks.")
    return _with_extra(guard)


def windows_volume_identity(device: str) -> str | None:
    letter = _letter(device)
    if letter is None or os.name != "nt":
        return None
    root = letter + "\\"
    serial = ctypes.c_ulong()
    max_comp = ctypes.c_ulong()
    flags = ctypes.c_ulong()
    name = ctypes.create_unicode_buffer(261)
    fs_name = ctypes.create_unicode_buffer(261)
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        root,
        name,
        261,
        ctypes.byref(serial),
        ctypes.byref(max_comp),
        ctypes.byref(flags),
        fs_name,
        261,
    )
    if not ok:
        return None
    free = ctypes.c_ulonglong()
    total = ctypes.c_ulonglong()
    avail = ctypes.c_ulonglong()
    ok = ctypes.windll.kernel32.GetDiskFreeSpaceExW(
        root,
        ctypes.byref(avail),
        ctypes.byref(total),
        ctypes.byref(free),
    )
    if not ok:
        return None
    return f"win:{int(serial.value):08X}:{int(total.value)}"


def windows_mount_state(device: str) -> str:
    """A Windows drive letter that exists is mounted. A missing letter is unknown."""
    if windows_volume_identity(device):
        return "mounted"
    return "unknown"


def linux_mount_state(device: str, runner) -> str:
    try:
        result = runner(["findmnt", "-n", "-o", "TARGET", device], timeout=8)
    except Exception:
        return "unknown"
    if result is None or result.timed_out or result.returncode is None:
        return "unknown"
    if (result.stdout or "").strip():
        return "mounted"
    if result.returncode == 1 and not (result.stderr or "").strip():
        return "unmounted"
    return "unknown"


def linux_volume_identity(device: str, runner) -> str | None:
    try:
        result = runner(["blkid", "-o", "value", "-s", "UUID", device], timeout=8)
    except Exception:
        return None
    if result is None or result.returncode not in (0,) or not (result.stdout or "").strip():
        return None
    uuid = result.stdout.strip().splitlines()[0].strip().lower()
    if not FS_UUID.fullmatch(uuid):
        return None
    return "fsuuid:" + uuid


def _windows_guard(root: Path, runner) -> StickGuard:
    letter = ""
    try:
        letter = root.resolve().drive
    except OSError:
        letter = ""
    if not letter:
        return StickGuard(False, frozenset(), "The stick path has no drive letter.")
    try:
        result = runner(
            ["powershell", "-NoProfile", "-NonInteractive", "-Command", PS_DISK_MAP],
            timeout=25,
        )
    except Exception as exc:
        return StickGuard(False, frozenset(), f"The disk map could not be read ({exc}).")
    if result is None or result.returncode not in (0,) or not (result.stdout or "").strip():
        detail = ""
        if result is not None and result.stderr:
            detail = " " + result.stderr.strip().splitlines()[0][:180]
        return StickGuard(False, frozenset(), "The disk map could not be read." + detail)
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        return StickGuard(False, frozenset(), "The disk map was not valid.")
    if isinstance(payload, dict):
        payload = [payload]
    if not isinstance(payload, list):
        return StickGuard(False, frozenset(), "The disk map was not a list.")
    return guard_from_windows_map(payload, letter)


def _linux_guard(root: Path, runner) -> StickGuard:
    try:
        found = runner(["findmnt", "-no", "SOURCE", "-T", str(root)], timeout=8)
    except Exception as exc:
        return StickGuard(False, frozenset(), f"findmnt failed ({exc}).")
    if found is None or found.returncode not in (0,) or not (found.stdout or "").strip():
        return StickGuard(False, frozenset(), "findmnt did not name the stick device.")
    source = found.stdout.strip().splitlines()[0].strip()
    pkname = ""
    if source.startswith("/dev/") and "/mapper/" not in source and not source.startswith("/dev/loop"):
        try:
            info = runner(["lsblk", "-no", "PKNAME", source], timeout=8)
        except Exception:
            info = None
        if info is not None and info.returncode == 0 and (info.stdout or "").strip():
            pkname = info.stdout.strip().splitlines()[0].strip()
    return guard_from_linux(source, pkname)


def _with_extra(guard: StickGuard) -> StickGuard:
    if not guard.confident:
        return guard
    extra = os.environ.get("RESCUE_PROTECT", "")
    names = set(guard.names)
    for part in extra.split(","):
        part = part.strip().rstrip("\\/")
        if not part:
            continue
        letter = _letter(part)
        names.add(letter or part)
    if names == set(guard.names):
        return guard
    return StickGuard(True, frozenset(names), guard.detail)


def _letter(value: str) -> str | None:
    text = (value or "").strip().rstrip("\\/").upper()
    if len(text) == 1 and text.isalpha():
        text += ":"
    if re.fullmatch(r"[A-Z]:", text):
        return text
    return None


def _disk_index(value) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, str) and value.strip().isdigit():
        return int(value.strip())
    return None


def _parent_from_pkname(pkname: str) -> str | None:
    name = pkname[5:] if pkname.startswith("/dev/") else pkname
    if WHOLE.fullmatch(name):
        return "/dev/" + name
    return None


def _parent_from_node(node: str) -> str | None:
    if not RAW_NODE.fullmatch(node):
        return None
    parent = parent_disk(node)
    return parent if _parent_from_pkname(parent) else None

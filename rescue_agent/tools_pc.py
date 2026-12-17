"""PC diagnostics. Opening a filesystem for a check or a repair requires confirmation."""

from __future__ import annotations

import json
import os
import platform
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from rescue_agent.devices import check_argv, check_smart_device, check_volume, repair_argv
from rescue_agent.proc import ProcResult, program_available, run_allowed
from rescue_agent.protect import (
    StickGuard,
    linux_mount_state,
    linux_volume_identity,
    windows_mount_state,
    windows_volume_identity,
)

Runner = Callable[..., ProcResult]

PS_DISKS = (
    "$disks = @(Get-CimInstance Win32_DiskDrive | Select-Object Index, Model, Size, Status, InterfaceType); "
    "$vols = @(Get-CimInstance Win32_LogicalDisk | Select-Object DeviceID, VolumeName, FileSystem, Size, FreeSpace, DriveType); "
    "[pscustomobject]@{disks=$disks; volumes=$vols} | ConvertTo-Json -Depth 4"
)

PS_EVENTS = (
    "$start = (Get-Date).AddDays(-2); "
    "$rows = @(Get-WinEvent -FilterHashtable @{LogName='System'; Level=1,2; StartTime=$start} -MaxEvents 20 -ErrorAction SilentlyContinue | "
    "Select-Object TimeCreated, Id, ProviderName, @{n='Message';e={ if ($_.Message) { $_.Message.Substring(0, [Math]::Min(240, $_.Message.Length)) } else { '' } }}); "
    "$rows | ConvertTo-Json -Depth 3"
)


@dataclass
class Tool:
    name: str
    description: str
    writes: bool
    run: Callable[[dict], dict]
    validate: Callable[[dict], None]
    preview: Callable[[dict], list] | None = None
    identity: Callable[[dict], str | None] | None = None


@dataclass
class Context:
    host: str
    guard: StickGuard
    runner: Runner
    root: Path
    mount_state: Callable[[str], str] | None = None
    identify: Callable[[str], str | None] | None = None


def host_kind() -> str:
    if os.name == "nt":
        return "windows"
    if platform.system() == "Darwin":
        return "mac"
    return "linux"


def pc_tools(ctx: Context) -> list[Tool]:
    return [
        Tool("host_summary", "Operating system, CPU, and memory size.", False, lambda args: host_summary(ctx), _no_args),
        Tool("list_disks", "List disks and volumes. Does not change them.", False, lambda args: list_disks(ctx), _no_args),
        Tool(
            "smart_health",
            "SMART health for one disk. Argument device is PhysicalDrive0, E:, /dev/sda, or disk0.",
            False,
            lambda args: smart_health(ctx, args),
            lambda args: _require_smart(ctx, args),
        ),
        Tool("filesystem_usage", "Free space on mounted volumes.", False, lambda args: filesystem_usage(ctx), _no_args),
        Tool("memory_summary", "RAM size and a pointer to the boot-menu memory test.", False, lambda args: memory_summary(ctx), _no_args),
        Tool("kernel_log", "Recent error-level operating system messages.", False, lambda args: kernel_log(ctx), _no_args),
        Tool("boot_inventory", "Firmware boot entries, read only.", False, lambda args: boot_inventory(ctx), _no_args),
        Tool("repair_tools_present", "Which of smartctl, fsck, and chkdsk are installed in a system directory.", False, lambda args: repair_tools_present(), _no_args),
        Tool(
            "testdisk_list",
            "Explains that TestDisk is not launched. TestDisk opens disks read-write even for a list.",
            False,
            lambda args: testdisk_list(ctx),
            _no_args,
        ),
        Tool(
            "filesystem_check",
            "Filesystem check with no repair flag. Requires guided mode, an unmounted volume, and the disk id. Argument device is a partition or a Windows volume.",
            True,
            lambda args: _filesystem(ctx, args, repair=False),
            lambda args: _validate_fs(ctx, args),
            lambda args: check_argv(str(args.get("device")), ctx.host),
            lambda args: _disk_identity(ctx, args),
        ),
        Tool(
            "filesystem_repair",
            "Repair one unmounted filesystem after guided mode and a typed disk id. fsck -y or chkdsk /f. The command is not killed once it starts.",
            True,
            lambda args: _filesystem(ctx, args, repair=True),
            lambda args: _validate_fs(ctx, args),
            lambda args: repair_argv(str(args.get("device")), ctx.host),
            lambda args: _disk_identity(ctx, args),
        ),
    ]


def _no_args(args: dict) -> None:
    return None


def _require_smart(ctx: Context, args: dict) -> None:
    if "device" not in args:
        raise ValueError("Name the disk to check, for example PhysicalDrive0 or /dev/sda.")
    check_smart_device(str(args["device"]), ctx.host)


def _validate_fs(ctx: Context, args: dict) -> None:
    if "device" not in args:
        raise ValueError("Name the partition or volume to check.")
    canon = check_volume(str(args["device"]), ctx.host)
    blocked = ctx.guard.blocks(canon)
    if blocked:
        raise ValueError(blocked)
    state = _mount_of(ctx, canon)
    if state == "mounted":
        raise ValueError(f"{canon} is mounted. Unmount it before a check or repair. Nothing was changed.")
    if state != "unmounted":
        raise ValueError(f"Could not prove that {canon} is unmounted, so the check was refused.")


def _result(ok: bool, summary: str, data=None) -> dict:
    return {"ok": ok, "summary": summary, "data": data}


def _trim(text: str, limit: int = 8000) -> str:
    text = text or ""
    if len(text) <= limit:
        return text
    return text[:limit] + "\n...trimmed..."


def _mount_of(ctx: Context, device: str) -> str:
    if ctx.mount_state is not None:
        return ctx.mount_state(device)
    if ctx.host == "windows":
        return windows_mount_state(device)
    if ctx.host == "linux":
        return linux_mount_state(device, ctx.runner)
    return "unknown"


def _disk_identity(ctx: Context, args: dict) -> str | None:
    device = check_volume(str(args.get("device", "")), ctx.host)
    if ctx.identify is not None:
        return ctx.identify(device)
    if ctx.host == "windows":
        return windows_volume_identity(device)
    if ctx.host == "linux":
        return linux_volume_identity(device, ctx.runner)
    return None


def _run(ctx: Context, argv: list[str], timeout: int | None = 25, *, kill_on_timeout: bool = True) -> ProcResult:
    try:
        return ctx.runner(list(argv), timeout=timeout, kill_on_timeout=kill_on_timeout)
    except PermissionError as exc:
        return ProcResult(None, "", str(exc), False)


def _loads(text: str):
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {"raw": _trim(text, 4000)}


def host_summary(ctx: Context) -> dict:
    memory = _memory(ctx)
    data = {
        "platform": platform.platform(),
        "python": platform.python_version(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "host": ctx.host,
        "memory": memory,
    }
    total = memory.get("total_bytes")
    ram = f"{round(total / (1024 ** 3), 1)} GB RAM" if isinstance(total, int) else "RAM size unavailable"
    return _result(True, f"{data['platform']}. {ram}.", data)


def list_disks(ctx: Context) -> dict:
    if ctx.host == "windows":
        return _powershell_result(ctx, PS_DISKS, "Windows disk and volume list.", 30)
    if ctx.host == "mac":
        result = _run(ctx, ["diskutil", "list"], 20)
        if result.returncode is None:
            return _result(False, result.stderr.strip(), None)
        return _result(True, "diskutil list.", _trim(result.stdout))
    if program_available("lsblk"):
        result = _run(ctx, ["lsblk", "-J", "-o", "NAME,SIZE,TYPE,FSTYPE,MOUNTPOINT,MODEL,TRAN"], 20)
        data = _loads(result.stdout) if result.stdout.strip() else {"stderr": _trim(result.stderr)}
        return _result(bool(result.stdout.strip()), "lsblk disk list.", data)
    partitions = Path("/proc/partitions")
    if partitions.is_file():
        return _result(True, "lsblk is not installed. /proc/partitions follows.", _trim(partitions.read_text(encoding="utf-8", errors="replace")))
    return _result(False, "No disk listing tool is available.", None)


def smart_health(ctx: Context, args: dict) -> dict:
    device = check_smart_device(str(args["device"]), ctx.host)
    if not program_available("smartctl"):
        return _result(False, "smartctl is not installed. SystemRescue includes it. On Windows, install smartmontools and leave it on the USB.", {"device": device})
    result = _run(ctx, ["smartctl", "-H", "-A", "--json=c", device], 30)
    if not result.stdout.strip():
        result = _run(ctx, ["smartctl", "-H", "-A", device], 30)
    # smartctl uses a bit mask. Output matters more than a zero exit code.
    ok = bool(result.stdout.strip()) and not result.timed_out
    data = _loads(result.stdout) if result.stdout.strip().startswith("{") else _trim(result.stdout + "\n" + result.stderr)
    return _result(ok, f"SMART reading for {device}. smartctl exit {result.returncode}.", data)


def filesystem_usage(ctx: Context) -> dict:
    if ctx.host == "windows":
        return _powershell_result(
            ctx,
            r"@(Get-CimInstance Win32_LogicalDisk | Select-Object DeviceID, FileSystem, Size, FreeSpace, VolumeName) | ConvertTo-Json -Depth 3",
            "Free space on Windows volumes.",
            20,
        )
    result = _run(ctx, ["df", "-hP"], 15)
    if result.returncode is None:
        return _result(False, result.stderr.strip(), None)
    return _result(result.returncode == 0, "Filesystem free space.", _trim(result.stdout))


def memory_summary(ctx: Context) -> dict:
    memory = _memory(ctx)
    note = "A full memory test has to run from the SystemRescue or Memtest boot menu before an operating system starts. This screen only reports the size."
    return _result(True, note, memory)


def kernel_log(ctx: Context) -> dict:
    if ctx.host == "windows":
        return _powershell_result(ctx, PS_EVENTS, "Recent critical and error events from the Windows System log.", 30)
    if ctx.host == "mac":
        return _result(False, "macOS kernel logs are not collected by this version. Use list_disks for the disk list.", None)
    chunks = []
    if program_available("journalctl"):
        result = _run(ctx, ["journalctl", "-p", "err", "-b", "-n", "40", "--no-pager"], 20)
        if result.stdout.strip():
            chunks.append(_trim(result.stdout, 4000))
    if program_available("dmesg"):
        result = _run(ctx, ["dmesg", "--level=err,warn"], 15)
        if result.returncode not in (0, None) or not result.stdout.strip():
            result = _run(ctx, ["dmesg"], 15)
        if result.stdout.strip():
            lines = result.stdout.splitlines()[-80:]
            chunks.append("\n".join(lines))
    if not chunks:
        return _result(False, "dmesg and journalctl did not return any lines. Root is often required.", None)
    return _result(True, "Recent kernel and service errors.", _trim("\n\n".join(chunks)))


def boot_inventory(ctx: Context) -> dict:
    if ctx.host == "windows":
        result = _run(ctx, ["bcdedit", "/enum"], 20)
        if result.returncode is None:
            return _result(False, "bcdedit is not available.", None)
        text = _trim(result.stdout or result.stderr)
        ok = result.returncode == 0
        return _result(ok, "bcdedit /enum is read only. Administrator rights may be required.", text)
    if ctx.host == "mac":
        return _result(False, "Firmware boot entries are read from SystemRescue with efibootmgr.", None)
    if not program_available("efibootmgr"):
        return _result(False, "efibootmgr is not installed.", None)
    result = _run(ctx, ["efibootmgr", "-v"], 15)
    return _result(bool(result.stdout.strip()), "efibootmgr -v is read only.", _trim(result.stdout or result.stderr))


def repair_tools_present() -> dict:
    names = ["smartctl", "fsck", "chkdsk"]
    found = {name: program_available(name) for name in names}
    present = [name for name, path in found.items() if path]
    missing = [name for name, path in found.items() if not path]
    summary = (
        "Installed in a system directory: "
        + (", ".join(present) if present else "none")
        + ". Missing: "
        + (", ".join(missing) if missing else "none")
        + ". TestDisk and GParted are not launched by this agent."
    )
    return _result(True, summary, found)


def testdisk_list(ctx: Context) -> dict:
    del ctx
    return _result(
        False,
        "TestDisk is not launched by this agent. It opens disks read-write even for a list. "
        "Run it yourself from a terminal if you need partition recovery.",
        None,
    )


def _filesystem(ctx: Context, args: dict, repair: bool) -> dict:
    device = check_volume(str(args["device"]), ctx.host)
    argv = repair_argv(device, ctx.host) if repair else check_argv(device, ctx.host)
    blocked = ctx.guard.blocks(device)
    if blocked:
        return _result(False, blocked, {"argv": argv})
    state = _mount_of(ctx, device)
    if state != "unmounted":
        summary = (
            f"{device} is mounted. Unmount it before a check or repair. Nothing was changed."
            if state == "mounted"
            else f"Could not prove that {device} is unmounted, so the command was not started."
        )
        return _result(False, summary, {"argv": argv})
    # A checker that ignores its no-change flag can still write. Do not kill either command.
    result = _run(ctx, argv, timeout=None, kill_on_timeout=False)
    if result.returncode is None:
        return _result(False, result.stderr.strip() or "The command did not finish.", {"argv": argv})
    label = "Repair" if repair else "Filesystem check"
    ok = result.returncode in (0, 1) and not result.timed_out
    return _result(
        ok,
        f"{label} finished with exit {result.returncode}.",
        {"argv": argv, "stdout": _trim(result.stdout), "stderr": _trim(result.stderr)},
    )


def _powershell_result(ctx: Context, script: str, summary: str, timeout: int) -> dict:
    if not program_available("powershell"):
        return _result(False, "PowerShell is not available in a system directory.", None)
    result = ctx.runner(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        timeout=timeout,
        kill_on_timeout=True,
    )
    if result.returncode not in (0, None) and not result.stdout.strip():
        return _result(False, _trim(result.stderr or "PowerShell failed."), None)
    data = _loads(result.stdout) if result.stdout.strip() else {"stderr": _trim(result.stderr)}
    return _result(bool(result.stdout.strip()), summary, data)


def _memory(ctx: Context) -> dict:
    if ctx.host == "windows":
        return _windows_memory()
    if ctx.host == "mac":
        result = _run(ctx, ["sysctl", "-n", "hw.memsize"], 8)
        try:
            total = int(result.stdout.strip())
        except ValueError:
            total = None
        return {"total_bytes": total}
    info: dict[str, str] = {}
    meminfo = Path("/proc/meminfo")
    if meminfo.is_file():
        for line in meminfo.read_text(encoding="utf-8", errors="replace").splitlines():
            if ":" not in line:
                continue
            key, value = line.split(":", 1)
            info[key.strip()] = value.strip()
    total = _kb(info.get("MemTotal"))
    available = _kb(info.get("MemAvailable"))
    return {"total_bytes": total, "available_bytes": available, "meminfo": {k: info[k] for k in ("MemTotal", "MemAvailable", "MemFree", "SwapTotal") if k in info}}


def _kb(value: str | None) -> int | None:
    if not value:
        return None
    parts = value.split()
    try:
        number = int(parts[0])
    except (ValueError, IndexError):
        return None
    if len(parts) > 1 and parts[1].lower().startswith("kb"):
        return number * 1024
    return number


def _windows_memory() -> dict:
    import ctypes

    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    status = MEMORYSTATUSEX()
    status.dwLength = ctypes.sizeof(status)
    ok = ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status))
    if not ok:
        return {}
    return {
        "total_bytes": int(status.ullTotalPhys),
        "available_bytes": int(status.ullAvailPhys),
        "load_percent": int(status.dwMemoryLoad),
    }

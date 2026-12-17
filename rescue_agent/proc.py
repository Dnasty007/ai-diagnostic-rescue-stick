"""Run a fixed allowlist of diagnostic programs. The shell is never used."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

ALLOWED = {
    "smartctl",
    "smartctl.exe",
    "lsblk",
    "findmnt",
    "blkid",
    "dmesg",
    "journalctl",
    "df",
    "fsck",
    "efibootmgr",
    "chkdsk",
    "chkdsk.exe",
    "bcdedit",
    "bcdedit.exe",
    "powershell",
    "powershell.exe",
    "diskutil",
    "sysctl",
}


@dataclass
class ProcResult:
    returncode: int | None
    stdout: str
    stderr: str
    timed_out: bool = False


def system_dirs() -> list[Path]:
    if os.name == "nt":
        root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        return [
            root / "System32",
            root / "System32" / "WindowsPowerShell" / "v1.0",
            root / "SysWOW64",
            root / "SysWOW64" / "WindowsPowerShell" / "v1.0",
        ]
    return [Path("/usr/sbin"), Path("/usr/bin"), Path("/sbin"), Path("/bin")]


def stick_tool_dirs() -> list[Path]:
    root = os.environ.get("RESCUE_ROOT", "")
    if not root:
        return []
    base = Path(root)
    return [base / "runtime" / "tools", base / "runtime" / "bin"]


def resolve_program(name: str) -> str:
    """Find an allowlisted program in a system directory, never on PATH."""
    if not isinstance(name, str) or not name or name != Path(name).name:
        raise PermissionError("Name the program only. A path is not accepted.")
    leaf = name.lower()
    if leaf not in ALLOWED:
        raise PermissionError(f"{leaf} is not an allowed diagnostic program.")
    candidates = [name]
    if os.name == "nt" and not leaf.endswith(".exe"):
        candidates.append(name + ".exe")
    for directory in system_dirs() + stick_tool_dirs():
        for candidate in candidates:
            path = directory / candidate
            if path.is_file():
                return str(path)
    raise PermissionError(f"{leaf} was not found in a system directory.")


def program_available(name: str) -> str | None:
    try:
        return resolve_program(name)
    except PermissionError:
        return None


def run_allowed(argv: list[str], timeout: int | None = 25, *, kill_on_timeout: bool = True) -> ProcResult:
    if not argv:
        raise PermissionError("Refusing an empty command.")
    for arg in argv:
        if not isinstance(arg, str) or "\x00" in arg or "\n" in arg or "\r" in arg:
            raise PermissionError("Refusing a command argument that contains a newline or a null.")
    resolved = [resolve_program(argv[0]), *argv[1:]]
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
        "stdout": subprocess.PIPE,
        "stderr": subprocess.PIPE,
        "text": True,
        "shell": False,
    }
    if os.name == "nt":
        kwargs["creationflags"] = 0x08000000
    proc = subprocess.Popen(resolved, **kwargs)
    try:
        out, err = proc.communicate(timeout=timeout)
    except subprocess.TimeoutExpired:
        if not kill_on_timeout:
            return ProcResult(
                None,
                "",
                "Timed out. The command is still running and was not killed.",
                True,
            )
        proc.kill()
        out, err = proc.communicate()
        return ProcResult(
            proc.returncode,
            out or "",
            (err or "") + "\nTimed out. The command was stopped.",
            True,
        )
    return ProcResult(proc.returncode, out or "", err or "", False)

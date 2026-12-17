"""Device-name checks for disk tools.

The model may only name a disk or volume that matches these patterns.
Repair commands are built here so the model cannot choose the program.
"""

from __future__ import annotations

import re

LINUX_PART = re.compile(
    r"^/dev/(sd[a-z]\d+|vd[a-z]\d+|nvme\d+n\d+p\d+|mmcblk\d+p\d+)$"
)
LINUX_NODE = re.compile(
    r"^/dev/(sd[a-z]\d*|vd[a-z]\d*|nvme\d+n\d+(p\d+)?|mmcblk\d+(p\d+)?)$"
)
WIN_VOL = re.compile(r"^[A-Za-z]:$")
WIN_PHYS = re.compile(r"^(?:PhysicalDrive|pd)(\d+)$", re.IGNORECASE)
OBD_PORT = re.compile(r"^(COM\d+|/dev/tty(?:USB|ACM)\d+|/dev/cu\.[A-Za-z0-9_-]{1,40})$")


def parent_disk(device: str) -> str:
    """Return the whole-disk name for a partition, volume, or disk."""
    if WIN_VOL.fullmatch(device):
        return device[0].upper() + ":"
    nvme = re.match(r"(/dev/nvme\d+n\d+)", device)
    if nvme:
        return nvme.group(1)
    mmc = re.match(r"(/dev/mmcblk\d+)", device)
    if mmc:
        return mmc.group(1)
    generic = re.match(r"(/dev/[a-z]+)", device)
    if generic:
        return generic.group(1)
    return device


def is_protected(device: str, protected: set[str]) -> bool:
    if not device or not protected:
        return False
    parent = parent_disk(device)
    raw = {device, device.upper()}
    for item in protected:
        if not item:
            continue
        if item in raw or item.upper() in raw:
            return True
        if parent_disk(item) == parent:
            return True
    return False


def check_volume(device: str, host: str) -> str:
    """Canonical partition or Windows volume. Raises ValueError when refused."""
    if not isinstance(device, str):
        raise ValueError("The device name has to be text.")
    device = device.strip()
    if host == "mac":
        raise ValueError(
            "Disk repair is not available from the macOS launcher. Boot SystemRescue to repair a disk."
        )
    if host == "windows":
        if not WIN_VOL.fullmatch(device):
            raise ValueError("On Windows, name a volume like E:")
        return device[0].upper() + ":"
    if not LINUX_PART.fullmatch(device):
        raise ValueError(
            "Name a partition such as /dev/sdb1, /dev/nvme0n1p2, or /dev/mmcblk0p1. Whole-disk names are refused."
        )
    return device


def check_smart_device(device: str, host: str) -> str:
    if not isinstance(device, str):
        raise ValueError("The device name has to be text.")
    device = device.strip()
    if host == "windows":
        match = WIN_PHYS.fullmatch(device)
        if match:
            return r"\\.\PhysicalDrive" + match.group(1)
        if WIN_VOL.fullmatch(device):
            return device[0].upper() + ":"
        raise ValueError("On Windows, SMART wants PhysicalDrive0 or a volume like E:")
    if host == "mac":
        if re.fullmatch(r"disk\d+(s\d+)?", device):
            return device
        raise ValueError("On macOS, SMART wants a disk id like disk0.")
    if not LINUX_NODE.fullmatch(device):
        raise ValueError("Name a disk such as /dev/sda or /dev/nvme0n1.")
    return device


def check_obd_port(port: str | None) -> str | None:
    if port is None or port == "":
        return None
    if not isinstance(port, str) or not OBD_PORT.fullmatch(port.strip()):
        raise ValueError("The OBD port must look like COM3 or /dev/ttyUSB0.")
    return port.strip()


def ensure_not_protected(device: str, protected: set[str]) -> None:
    if is_protected(device, protected):
        raise ValueError(
            f"{device} is the rescue drive or another protected disk. It will not be checked or repaired."
        )


def check_argv(device: str, host: str) -> list[str]:
    canon = check_volume(device, host)
    if host == "windows":
        return ["chkdsk", canon]
    return ["fsck", "-n", canon]


def repair_argv(device: str, host: str) -> list[str]:
    canon = check_volume(device, host)
    if host == "windows":
        return ["chkdsk", canon, "/f"]
    return ["fsck", "-y", canon]

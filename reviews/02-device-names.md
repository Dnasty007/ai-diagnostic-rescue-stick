# Device names

Repair targets are otherwise tight. `check_volume` allows only `X:` or a Linux partition (`/dev/sdb1`, `/dev/nvme0n1p2`, `/dev/mmcblk0p1`). Whole disks are rejected. `repair_argv` (`devices.py` 115–119) ignores every argument except that name and always returns `chkdsk X: /f` or `fsck -y`. `agent.py` 146–149 stores the canonical name; `tools_pc.py` 289–291 builds the argv again from it. Trailing slash, UNC, and `\\.\` do not pass `WIN_VOL`. Standard parents are correct: `/dev/nvme0n1p2` → `/dev/nvme0n1`, `/dev/mmcblk0p1` → `/dev/mmcblk0`, including `mmcblk10` vs `mmcblk1`.

## High — Linux protection fails open

`tools_pc.py` 73–81, `devices.py` 38–50.

`protected_from_root` swallows every `findmnt` failure. On success it keeps `parent_disk` of the first SOURCE line only. `is_protected` returns False when the set is empty (line 39). Sources that are not a raw sd/vd/nvme/mmc node do not match an allowed partition: `overlay` stays `overlay`, `/dev/mapper/name` becomes `/dev/mapper`, `/dev/dm-0` becomes `/dev/dm`, `/dev/disk/by-uuid/...` becomes `/dev/disk`. None of those equal `parent_disk("/dev/sdb1")`.

`ensure_not_protected` then allows the repair, and `repair_argv` runs `fsck -y` on that partition. A missing `findmnt`, or a copy-to-RAM root whose SOURCE is `overlay` (see `docs/BOOT.md`), leaves the USB unprotected with no error.

Fix: if the block device behind `RESCUE_ROOT` cannot be resolved, refuse `filesystem_check` and `filesystem_repair`. Resolve SOURCE through `/sys/dev/block` or `lsblk -no PKNAME` to the whole disk. Treat `overlay`, `tmpfs`, `mapper`, and `dm-*` as unresolved, not as a parent name.

## Medium — Windows letter is not a disk; protected names are not canonical

`devices.py` 24–25 and 43–48, `tools_pc.py` 65–72.

`parent_disk` of a volume returns that letter. `is_protected("F:", {"E:"})` is false, so another letter on the same stick (Ventoy’s second volume) can be `chkdsk F: /f`. `RESCUE_PROTECT` is inserted raw. `E:\`, `E:/`, and `\\.\E:` do not match canonical `E:` (`parent_disk("E:\\")` stays `E:\`). Those forms are rejected as targets (`devices.py` 17, 62–65) but fail open as protection entries. `/DEV/SDA` also misses `/dev/sda1` because the generic parent pattern is `[a-z]` only (line 32).

Fix: canonicalize every protected entry the same way as a target (strip a trailing `\` or `/`, uppercase the letter, lowercase `/dev`). On Windows, map the stick letter to a `PhysicalDriveN` and reject every volume on that disk.

## Low — NVMe controller names collapse to `/dev/nvme`

`devices.py` 26–34.

Namespace and mmc paths are fine. A name the nvme regex misses falls through to `(/dev/[a-z]+)`, so `parent_disk("/dev/nvme0")` and `parent_disk("/dev/nvme0c0n1")` are `/dev/nvme`. `is_protected("/dev/nvme0n1p2", {"/dev/nvme0"})` is false. `findmnt` usually returns the namespace, so the automatic path is unaffected; `RESCUE_PROTECT=/dev/nvme0` is not.

Fix: if the string starts with `/dev/nvme`, accept only `nvme\d+n\d+` and do not use the letter-only fallback. Do not shorten a controller node to `/dev/nvme`.

## Low — Unicode digits are copied into the repair argv

`devices.py` 11–18 and 115–119.

`\d` is not `[0-9]`. `check_volume("/dev/sda١", "linux")` succeeds, and `repair_argv` returns `["fsck", "-y", "/dev/sda١"]`. `PhysicalDrive٠` becomes `\\.\PhysicalDrive٠` (line 80). The confirmation text can look like the ASCII node. It is still one argv slot, with `shell` false, so this does not add flags. No other model field reaches `repair_argv`.

Fix: compile these patterns with `re.ASCII`, or write `[0-9]` instead of `\d`.

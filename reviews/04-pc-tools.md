# PC tools

## high — `rescue_agent/tools_pc.py:101`, `rescue_agent/tools_pc.py:283`
`testdisk_list` is `writes=False` and runs `testdisk /list` with no device and no `ensure_not_protected`. Current TestDisk still sets `TESTDISK_O_RDWR` for `/list`. On Linux `file_test_availability` then issues `BLKFLSBUF` on every disk it opens: write back dirty block-cache pages, then invalidate the cache. The rescue disk is in that scan. The 20s kill does not undo a flush that already ran.
Fix: do not call TestDisk from a read tool. If a list is required, one non-protected device, read-only open, no `BLKFLSBUF`.

## high — `rescue_agent/tools_pc.py:103`, `rescue_agent/devices.py:108`
`filesystem_check` is marked read. Windows runs `chkdsk X:` with no `/f`. Microsoft says that does not fix errors, but on an in-use volume it reports spurious ones. Linux runs `fsck -n`. e2fsck will do that on a mounted filesystem and says the results are not valid. `fsck(8)` says `-n` is not honored by every checker (`fsck.reiserfs` hides corruption; `fsck.minix` rejects `-n`). `fsck.xfs` and `fsck.btrfs` exit 0 without checking, so `_filesystem` reports a clean check. Nothing tests whether the volume is mounted.
Fix: refuse mounted volumes. Use a real read-only checker per type (`e2fsck -n` only when unmounted, `xfs_repair -n`, `btrfs check --readonly`). Do not treat a stub's exit 0 as healthy.

## high — `rescue_agent/tools_pc.py:289`, `rescue_agent/devices.py:115`
`filesystem_repair` runs `fsck -y` or `chkdsk /f` with no mount check. `e2fsck -y` answers yes to the mounted-filesystem warning and can corrupt a live volume. `chkdsk /f` on a busy volume asks `Y/N` to schedule a boot-time repair. `proc.py` never sets `stdin=DEVNULL` and on Windows uses `CREATE_NO_WINDOW`, so that prompt is not the typed confirmation. The call then sits until the 120s timeout. `proc.kill()` is SIGKILL, so a repair that started is cut off mid-write. The summary still says "finished". `ok` requires exit 0, but a repair that fixed errors is exit 1 for both `fsck` and `chkdsk` (fsck 2 means reboot).
Fix: refuse mounted filesystems. Do not kill a repair on a 120s timer. Drive the Windows prompt from the confirmation, or fail if the volume cannot be locked. Treat fsck 0/1/2 and chkdsk 0/1 as finished, and put the code in `data`.

## high — `rescue_agent/tools_pc.py:207`
`smart_health` sets `ok` from non-empty stdout and ignores the smartctl bitmask. Bit 0 (bad arguments) and bit 1 (open failed) still print text, so a failed read is `ok: true`. Bit 3 (DISK FAILING) prints JSON and is also `ok: true`. The plain-text retry runs only when stdout is empty, so an older smartctl that prints usage for `--json=c` never falls back.
Fix: `ok` is false when `(returncode & 0x3)` or the command timed out. Record the code in `data` and say when bit 3 is set. Retry without `--json` when stdout is not JSON.

## high — `rescue_agent/tools_pc.py:63`
`protected_from_root` on Windows stores only `Path.drive` (`E:`). `parent_disk` of a volume is that letter, so another volume on the same stick is checked and repaired. On Linux, `findmnt` errors are swallowed. A non-block SOURCE (`overlay`, `/dev/loop0`, `/dev/mapper/...`) is stored as a string that does not match `/dev/sdX`, so the set is empty and the stick can be `fsck -y`'d. macOS adds nothing unless `RESCUE_PROTECT` is set. `testdisk_list` and `smart_health` never call `ensure_not_protected`.
Fix: resolve the stick to a whole-disk id (Windows disk number and every volume on it; Linux backing device of loop, dm, or overlay) and fail closed if that lookup fails. Apply it to every disk tool.

## medium — `rescue_agent/tools_pc.py:243`
If `dmesg --level=err,warn` fails or prints nothing, `kernel_log` runs plain `dmesg` and still returns `ok` with the summary "Recent kernel and service errors", keeping the last 80 unfiltered lines.
Fix: label the fallback as unfiltered, or fail when the level filter is unsupported.

## medium — `rescue_agent/tools_pc.py:29`, `rescue_agent/tools_pc.py:302`
`PS_EVENTS` pipes `$rows` to `ConvertTo-Json`. In Windows PowerShell 5.1 an empty array writes nothing (checked here: only a trailing marker came out), so no recent errors becomes `ok: false`. `-ErrorAction SilentlyContinue` also hides access denied. `_powershell_result` ignores `timed_out`: a killed `Get-CimInstance` that printed any stdout is `ok: true`. `Win32_LogicalDisk` in `list_disks` and `filesystem_usage` can stall on a disconnected mapped drive until the 20–30s kill drops the whole report.
Fix: `ConvertTo-Json -InputObject $rows`. Do not swallow event-log errors. Treat `timed_out` as failure. Skip DriveType 4, or give each query its own timeout.

## medium — `rescue_agent/tools_pc.py:204`
`smartctl -H -A` does not pass `-n standby`, so a spun-down disk is woken up. On a failing drive that spin-up is a change the read did not need.
Fix: pass `-n standby` and report the skip instead of waking the disk.

# POSIX launch

## 1. High
- File: `live/autorun/autorun-rescue:2-3` (name `autorun-rescue`); installed by `builder/build-usb.sh:31`; `docs/BOOT.md:9` and `:25`.
- What is wrong: The comment says SystemRescue runs any file whose name begins with `autorun`. Current `sysrescue-autorun` only opens `autorun` plus one suffix from empty, `0-9`, or `A-F` (`search_autoruns` joins `autorun{ext}`). `autorun-rescue` is never copied or executed. YAML could point at it; the stick the builder writes does not.
- Why it matters: The automatic boot path in BOOT.md never starts, including a remaster that keeps this filename. Ventoy already often hides the data-partition `autorun/` folder; the bad name fails the case where that folder is the real boot device too.
- Fix: Install the script as `autorun` or `autorun0`. Keep passing `--background`.

## 2. High
- File: `live/autorun/autorun-rescue:18-29`, exit at `:34`.
- What is wrong: Under `/mnt`, `/media`, and `/run/media` the walk is only two levels, and each level is tested for `rescue_agent/__main__.py` directly. A normal udisks mount is `/run/media/<user>/<label>/rescue-stick`, which is a third level. The same miss happens for `/media/<user>/<label>/rescue-stick`. Explicit hits at `/rescue-stick`, `/run/archiso/bootmnt/rescue-stick`, and `/mnt/rescue-stick` still work. There is no search relative to `$0` (SystemRescue runs a temp copy, so that would be wrong anyway).
- Why it matters: The project can be mounted and the script still logs "project folder not found" and exits 0. Boot continues, and the agent never starts. BOOT.md's manual `mount /dev/sdb1 /mnt` path is the one that does work, because that is only one level down.
- Fix: Match `rescue-stick/rescue_agent/__main__.py` one level deeper, or search `*/rescue-stick` and `*/*/rescue-stick`.

## 3. Medium
- File: `docs/BOOT.md:25-27` versus `live/autorun/autorun-rescue:12`.
- What is wrong: BOOT.md says to use the copy-to-RAM entry and that this script finds the project on `/rescue-stick` or common mount points. SystemRescue's copy-to-RAM keeps the `autorun` directory and drops the rest of the boot medium, so `/run/archiso/bootmnt/rescue-stick` is gone. `/rescue-stick` exists only when the tree was placed in airootfs or an SRM, not when it was only added beside the squashfs.
- Why it matters: The boot entry the doc recommends for freeing the USB is the one where an ISO-root copy is invisible. The script exits 0, which avoids a failed boot and also skips the agent.
- Fix: Put the project in an SRM or airootfs at `/rescue-stick`. Do not describe copy-to-RAM as a way to start a tree that lives only on the ISO filesystem.

## 4. Medium
- File: `launch/rescue-stick.sh:12` and `:42-43`, `:54-58`.
- What is wrong: Logs and pid files are always under `$ROOT/logs`. `mkdir` failure is ignored (`set -e` is off). On the ISO path candidate, `/run/archiso/bootmnt` is not writable, so the redirections fail, the background commands exit at once, and the script still exits 0.
- Why it matters: Autorun treats that as success. Nothing stays up on port 8765, and the pid files either are not written or name a process that already died.
- Fix: If `$ROOT/logs` is not writable, use `/var/tmp/rescue-stick`. If the agent is not running after the start, exit non-zero so autorun's log shows it.

## 5. Medium
- File: `launch/rescue-stick.sh:39-43`; binary choice is `rescue_agent/agent.py:267-274`; pin is `builder/manifest.json:9-12`.
- What is wrong: The only Linux llama.cpp archive is `llama-b13382-bin-ubuntu-x64.tar.gz`. The shell execs whatever `paths` prints, with no `ldd`, no `--version`, and no check that the process is still alive. `find_llama` also accepts `llama-server.exe`, so a stick built with `build-usb.ps1 -DownloadRuntime` (the README path) makes this script try to exec a Windows PE file on SystemRescue. `$!` is stored either way. The script does not wait for port 8080 after the start; `LlamaClient.available` (`rescue_agent/llm.py:35-40`) then caches a failed probe for 30 seconds.
- Why it matters: A loader rejection (wrong OS binary, or an Ubuntu build whose glibc/libstdc++ does not match) is only a line in `logs/llama-server.log`. The console already said the server is starting. The checklist still runs, as BOOT.md says, but the model does not. SystemRescue 13.03 does ship glibc 2.44 and libgomp, so this review does not claim a proven `GLIBC_2.xx not found` for this exact tarball. The same `exec` is what `launch/macos/rescue-stick.command:3` runs, and `build-usb.sh --download-runtime` downloads that Ubuntu archive on a Mac too.
- Fix: Probe the binary and delete the pid file if it dies. Do not treat `llama-server.exe` as a Unix server. For the remaster, use a `llama-server` already tested on that image, which BOOT.md already asks for, and wait until `127.0.0.1:8080` answers or the log shows the loader error.

## Checked, not reported
- Word-splitting: `rescue-stick.sh`, `autorun-rescue`, and `rescue-stick.command` quote `$@`, paths, and `"$base"/*`. No unquoted split.
- Killing a PID: these scripts never signal a process. They only write `$!`. A dead Ubuntu or PE process leaves a stale pid file (item 5); nothing here kills a reused pid.
- Blocking boot: `autorun-rescue:39` passes `--background` and `:40` exits 0. `rescue-stick.sh:61` is the foreground `serve` used by the manual command in `docs/BOOT.md:18`, after the desktop or root shell is up. That occupies that shell; it is not the autorun unit.
- Executable bit in git: this tree has no `.git` index and no `.gitattributes`, so a 100644 mode is not visible here. `rescue-stick.command:3` will fail with EACCES if `launch/rescue-stick.sh` is not executable. Autorun uses `sh`, and SystemRescue forces 0755 on the temp copy of a script it actually selects.

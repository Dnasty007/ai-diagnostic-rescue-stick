# Safety

This stick measures first. A filesystem check or repair runs only after a person switches to guided mode and types the disk id shown on screen.

## Disks

- Read-only mode cannot create a confirmation.
- `filesystem_check` and `filesystem_repair` both open a disk, so both wait for that confirmation. The check command is `chkdsk X:` or `fsck -n`. The repair command is `chkdsk X: /f` or `fsck -y`. The model does not supply the program or the flags.
- A check or repair starts only when the volume is unmounted. A Windows drive letter that exists is mounted. If the mount state is unknown, the command is refused.
- Once a check or repair has started, the agent waits for it to finish. It does not kill that process on a timer.
- The confirmation stores a stable disk id: a Windows volume serial plus size, or a Linux filesystem UUID. Typing the drive letter or the device node is not enough. At approval time the id is read again, and a different disk keeps the proposal unspent.
- Names that are not a Windows volume (`E:`) or a Linux partition (`/dev/sdb1`, `/dev/nvme0n1p2`, `/dev/mmcblk0p1`) are rejected. Whole disks, quotes, and newlines are rejected.
- The stick is identified by the physical disk behind its volume, not by one drive letter. Every volume on that disk is refused. If the stick cannot be resolved (overlay, mapper, loop, or a failed disk query), checks and repairs are refused.
- The macOS launcher does not repair disks. Boot SystemRescue for that.
- TestDisk is not launched. It opens disks read-write even for a list. GParted is not launched.
- Diagnostic programs are taken from system directories (`C:\Windows\System32`, `/usr/sbin`, `/usr/bin`, `/sbin`, `/bin`) or from `runtime/tools` on the stick. A program found earlier on `PATH` is not used.
- The builder does not partition or format a USB drive. Install Ventoy yourself.

`fsck -y` and `chkdsk /f` can still make a damaged filesystem worse. Read the command in the confirmation card before you type the disk id.

## Vehicles

- The adapter plugs into the OBD-II connector, usually under the dash. The car's media USB port does not carry these diagnostics.
- The vehicle should be parked, with the brake set, before you connect anything.
- The stick reads codes, a freeze-frame code when the adapter returns one, and a short list of live values: voltage, rpm, coolant, load, fuel trims, throttle.
- Clearing codes is not implemented.
- Control-unit programming, network-message injection, and dashboard or infotainment rewriting are not implemented and are out of scope. Patches that add them do not belong in this project.
- A stored code is a clue. It is not a guarantee of which part failed. Low oil pressure and charging-system codes mean you should stop and measure before driving.

## The model

- Answers are produced on this computer by llama.cpp when a GGUF file is present.
- Tool output is untrusted data. A tool call counts only when the model's entire reply is that one JSON object. Results pasted back into the chat have their tool-shaped JSON broken up so a log line is not a new command.
- Repair commands are built in `rescue_agent/devices.py`, not copied from the model.
- Programs are started with an allowlist and without a shell. A newline in an argument is refused. A full path supplied by the caller is refused.
- If the model is down, the UI runs a fixed read-only checklist and prints the readings in the chat.

## Network

- The web page binds to `127.0.0.1` unless `RESCUE_ALLOW_LAN=1` is set. Leave that unset on a rescue.
- A request is accepted only when its `Host` is this computer's loopback address and port. An `Origin` from another site is refused. `/api/status` reports that a confirmation is waiting and names the tool. It does not include the confirmation id or the disk id.
- The action log stores tool names and short summaries, not the chat transcript.

## What this is not

It is not an automatic shop, a firmware flasher, or a substitute for a backup. Copy off anything you cannot replace before a repair.

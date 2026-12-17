# Bootable mode

Ventoy is the boot menu. SystemRescue is the repair system. This repository does not redistribute either one.

## Prepare the USB

1. Install Ventoy on the stick with Ventoy's own program. Version 1.1.19 is the one named in `builder/manifest.json`.
2. Run `builder/build-usb.ps1` or `builder/build-usb.sh` with the USB as the target, and pass the SystemRescue ISO. The ISO lands in `ISOs/` on the first partition. Ventoy boots it from there.
3. The project lands in `rescue-stick/`. A copy of the autorun script lands in `autorun/autorun0`. SystemRescue executes `autorun` or `autorun` plus one character (`0-9` or `A-F`).

## Start a dead PC

Use the firmware boot menu (often F12, Esc, or F10) and choose the USB. In Ventoy, choose the SystemRescue ISO.

SystemRescue's own autorun looks at the boot device. When Ventoy boots an ISO, that device is often the virtual ISO, so `autorun/autorun0` on the data partition may not run by itself. After the desktop or the root shell is up:

1. Find the Ventoy partition. `lsblk` shows it. Mount it if it is not already mounted, for example `mount /dev/sdb1 /mnt`.
2. Run `sh /mnt/rescue-stick/launch/rescue-stick.sh`.
3. Open `http://127.0.0.1:8765/` in the live system's browser.

The Ubuntu llama.cpp build pinned for Linux may fail inside SystemRescue because the C library can differ. The checklist still runs. Disk tools that ship with SystemRescue (`lsblk`, `smartctl`, `testdisk`, `fsck`) are what the bootable path is for.

## Making autorun reliable

To have the agent start on every boot, remaster SystemRescue with `sysrescue-customize` and copy this project into the ISO at `/rescue-stick`, including a Linux `llama-server` you have already tested on that image. Install `live/autorun/autorun0` as the image autorun script. That script searches `/rescue-stick` and mount points four directories deep, including `/run/media/<user>/<label>/rescue-stick`. It starts the launcher in the background and exits 0 when the folder is missing so the live system still boots.

Select SystemRescue's copy-to-RAM boot entry when you want the USB partition free for inspection.

## Portable mode is separate

If the installed Windows, Linux, or macOS still boots, you do not need the ISO. Use the launcher under `launch/`. It does not change firmware boot entries.

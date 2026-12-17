# Install instructions for an AI agent

A person found this project and handed it to you. Your job is to make one USB stick bootable and complete. Work from a clone of https://github.com/Dnasty007/ai-diagnostic-rescue-stick. Read `builder/manifest.json` and use those URLs and SHA-256 pins. Leave the pins unchanged.

Done means all of these are true:

- Ventoy 1.1.19 is installed on the USB the person named.
- `ISOs/systemrescue-13.03-amd64.iso` is on that USB and matches the SystemRescue pin.
- `rescue-stick/` contains this project, `runtime/python/python.exe`, a `llama-server.exe` under `runtime/`, and `models/Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf`.
- `autorun/autorun0` is on the USB root.
- The script printed `READY` and a drive letter.

The downloads are about 4 GB. The model alone is 2.33 GB.

## Windows

Run these from the clone, in this order.

1. List USB disks. This writes nothing.

```text
powershell -NoProfile -ExecutionPolicy Bypass -File builder\prepare-usb.ps1 -List
```

Show the person every row: physical number, model, serial, size, and letters. An empty list means the stick is not plugged in. Ask them to plug it in and run the list again. If more than one USB is listed, ask which physical number they mean. The list hides boot and system disks.

2. Stop. Tell the person that the next command erases that USB. Ask them to type `ERASE-PHYDRIVE-N`, using the number they chose. Wait for that exact line. Do not type it yourself.

3. Open an elevated PowerShell. Ventoy cannot write the disk from a normal window. Run:

```text
powershell -NoProfile -ExecutionPolicy Bypass -File builder\prepare-usb.ps1 -PhyDrive N -Confirm ERASE-PHYDRIVE-N
```

The script checks that the disk is USB, checks the Ventoy and SystemRescue hashes, installs Ventoy with GPT and NTFS, then copies the project and downloads the runtime and the model. A hash mismatch deletes the bad file and stops. Do not pass `-SkipHash`. Do not add `/NOUSBCheck`.

4. Read the `READY` line. Confirm these paths exist on that letter:

- `ISOs\systemrescue-13.03-amd64.iso`
- `rescue-stick\launch\windows\RescueStick.bat`
- `rescue-stick\runtime\python\python.exe`
- `rescue-stick\runtime\` contains `llama-server.exe`
- `rescue-stick\models\Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf`
- `autorun\autorun0`

5. On a PC whose Windows still starts, run `RescueStick.bat` from the stick. Open `http://127.0.0.1:8765/` and send one sentence. Leave the mode on read-only. For a PC that does not boot, use the firmware boot menu and choose SystemRescue. Details are in `docs/BOOT.md`.

## Linux

List removable disks with `lsblk -d -o NAME,SIZE,MODEL,TRAN,RM`. Ask the person to name the USB, such as `/dev/sdb`. Wait until they type `ERASE-/dev/sdb` for that exact node. Download Ventoy 1.1.19 from the release page in the manifest and check the archive against the `sha256.txt` published next to it. Then:

```text
sudo bash Ventoy2Disk.sh -i -g /dev/sdX
```

Mount the large Ventoy data partition and run:

```text
sh builder/build-usb.sh /mount/point --download-runtime --download-model
```

Copy `systemrescue-13.03-amd64.iso` into `ISOs/` on that partition after its SHA-256 matches the manifest. The Windows script is the complete automated path. On Linux, keep the same pins and the same confirmation stop.

## Stop

Stop when the disk list is empty, when the person has not typed the erase line, when the disk is not USB, when a hash does not match, or when a path in the done list is missing. Say which check failed. Leave the stick unplugged from any car media port. This project reads an OBD-II adapter. It does not clear codes or program a vehicle.

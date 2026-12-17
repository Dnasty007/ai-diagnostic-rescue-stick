# AI Diagnostic Rescue Stick

A USB stick that boots a repair environment, or runs portably from a computer that still starts, and talks to a local model. The model reads disks, memory, and logs, explains them in plain language, and stops before anything that writes. An optional module reads a vehicle's OBD-II port. It does not clear codes or program the vehicle.

The agent and the tests use the Python standard library. Model weights, Ventoy, and the SystemRescue ISO are downloaded by you. They are not in this repository.

## What you need

| Piece | Minimum |
| --- | --- |
| USB | 16 GB, 32 GB is comfortable |
| RAM | 8 GB for the 4B Q4 model |
| Portable host | Windows 10 or newer, or Linux/macOS with Python 3.10+ |
| Dead PC | Firmware that can boot USB, plus the SystemRescue ISO |
| Vehicle | ELM327-style USB adapter on the OBD-II connector under the dash |

Details are in [docs/HARDWARE.md](docs/HARDWARE.md). Limits and warnings are in [SAFETY.md](SAFETY.md).

## Try it on this computer

From this folder:

```text
python -m unittest discover -s tests -v
python -m rescue_agent serve
```

Open `http://127.0.0.1:8765/`. With no model file, Send still runs a read-only checklist and prints the readings in the chat: host, disks, memory, free space, recent errors, and which repair programs are installed.

The page listens on `127.0.0.1` only.

## Put it on a USB stick

An agent that is handed this repository should follow [docs/AI-INSTALL.md](docs/AI-INSTALL.md). On Windows that is `builder\prepare-usb.ps1 -List`, then an elevated install after the person types `ERASE-PHYDRIVE-N`. The script installs Ventoy, checks the SystemRescue and runtime hashes, and copies this project onto the stick.

The copy step by itself still does not partition a drive:

1. Install [Ventoy](https://github.com/ventoy/Ventoy/releases/tag/v1.1.19) yourself, or let `prepare-usb.ps1` do that after the erase confirmation.
2. Download [SystemRescue](https://www.system-rescue.org/Download/) and remember the ISO path.
3. Stage the stick. On Windows, from this folder:

```text
powershell -NoProfile -ExecutionPolicy Bypass -File builder\build-usb.ps1 -Target E:\ -IsoPath C:\path\systemrescue-13.03-amd64.iso -DownloadRuntime -DownloadModel
```

`-DownloadRuntime` fetches the embeddable CPython build and the llama.cpp Windows CPU build pinned in `builder/manifest.json`. `-DownloadModel` fetches the 2.33 GB Qwen3 4B instruct Q4_K_M GGUF and checks its hash.

4. If Windows on the broken PC still boots, run `rescue-stick\launch\windows\RescueStick.bat` from the USB. Nothing is installed on that PC.
5. If it does not boot, use the firmware boot menu, start SystemRescue, and follow [docs/BOOT.md](docs/BOOT.md).

Linux and macOS staging:

```text
sh builder/build-usb.sh /mount/point --download-runtime --download-model
```

## How a session behaves

- **Read-only** is the start mode. Measurements run. Opening a filesystem for a check or a repair does not.
- **Guided** lets the model propose `filesystem_check` or `filesystem_repair` on an unmounted volume. The UI shows the exact command and a disk id (Windows volume serial and size, or Linux filesystem UUID). You type that id. The drive letter alone does not run the command.
- The rescue drive is refused. If the stick's physical disk cannot be identified, checks and repairs are refused.
- The model cannot pick the program. `fsck -y` and `chkdsk /f` are the only repair commands, and only after that typed confirmation.
- Switching back to read-only throws away a pending confirmation.
- Actions are appended to `logs/actions.jsonl`. Chat text is not.

## Vehicle module

Plug an ELM327-style adapter into this computer and into the vehicle's OBD-II port. Say "read the codes." The optional library is `requirements-obd.txt`. Without it, PC diagnostics still work and the OBD tools explain that they cannot connect.

See [docs/OBD.md](docs/OBD.md).

## Layout

```text
rescue_agent/     agent, tools, local web server
ui/               one HTML page, no network assets
launch/           Windows, Linux, and macOS start scripts
live/autorun/     SystemRescue autorun script
builder/          stage a USB tree and optionally download pinned files
docs/             boot, hardware, architecture, extensions
```

## Tests

```text
python -m unittest discover -s tests -v
```

The tests check device-name rules, the confirmation gate, OBD explanations, the offline checklist, and the local HTTP API. They do not need a model or a car.

## License

MIT. See [LICENSE](LICENSE).

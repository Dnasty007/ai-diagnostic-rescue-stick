# Docs accuracy

## 1. High
- Doc: `examples/sample-session.md` (the sample reply) and `README.md` (“Try it”, the checklist sentence).
- Claim: With the model down, the agent reports host, disks (including one that is not Healthy), memory, free space, recent errors or an administrator-rights note, and installed repair programs.
- Code: `Agent._offline` runs those six tools, then shows only each tool’s `summary`. `list_disks`, `filesystem_usage`, and `kernel_log` put the readings in `data`, which the reply and the UI trace never include. Summaries are labels such as “Windows disk and volume list.” Nothing filters SMART/disk `Status`, and no summary says the log needed administrator rights. Linux only says “Root is often required.” when both log tools return nothing.
- Fix: Quote the real summaries, or include `data` in the offline reply. Drop the unhealthy-disk and administrator-rights lines.

## 2. Medium
- Doc: `SAFETY.md` (Disks: the stick “is refused for checks and repairs”); `README.md` (“The rescue drive itself is refused”); `docs/ARCHITECTURE.md` (`open_agent` marks the volume or block device that contains `RESCUE_ROOT`).
- Claim: The rescue disk is identified and refused for checks and repairs.
- Code: `protected_from_root` adds the Windows drive letter, or on Linux the `findmnt` parent. macOS adds nothing unless `RESCUE_PROTECT` is set. Only `_validate_fs` calls `ensure_not_protected`. `smart_health` does not, so SMART of the stick volume or `PhysicalDriveN` / `/dev/sdX` still runs.
- Fix: Say protection is filesystem check/repair only, Windows volume letter or Linux parent disk, and not automatic on macOS. Call `ensure_not_protected` from SMART, or stop claiming every check is refused.

## 3. Medium
- Doc: `docs/HARDWARE.md` (“leave the default filename unset, or replace the file named in `rescue.json`”).
- Claim: Another GGUF is selected by clearing the default name or by editing `model_filename`.
- Code: `load_config` always falls back to `Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf`. `find_model` uses another `*.gguf` only when that file is absent. `launch/windows/RescueStick.ps1` `Find-Model` never reads `rescue.json`; it hardcodes that name, then takes an unsorted first `*.gguf`. The shell launcher does honor `rescue_agent paths`.
- Fix: Document “omit the default file, or set `model_filename`”, and make the Windows launcher use the same lookup.

## 4. Medium
- Doc: `docs/BOOT.md` (prepare step 2); `README.md` (Linux and macOS `build-usb.sh --download-runtime`); `docs/HARDWARE.md` (the builder checks SHA-256 of the llama.cpp archives and the default GGUF).
- Claim: Both builders copy the SystemRescue ISO into `ISOs/`. The same runtime flag stages Linux and macOS. Downloads are hash-checked.
- Code: Only `build-usb.ps1 -IsoPath` copies an ISO. `build-usb.sh` creates `ISOs/` and has no ISO argument. `--download-runtime` always downloads the Ubuntu x64 llama.cpp archive, including on macOS. It never fetches the manifest’s macOS arm64 archive or the Windows embeddable Python. Both builders skip the GGUF hash when the file is already `model.bytes` long. `build-usb.ps1 -SkipHash` skips hashes on a fresh download too.
- Fix: Document `-IsoPath` as Windows-only and tell shell users to copy the ISO themselves. Select the llama archive by OS. Hash the GGUF whenever it is kept.

## 5. Medium
- Doc: `SAFETY.md` (“The model”: answers come from llama.cpp when a GGUF is present).
- Claim: A GGUF file on the stick is enough for local model answers.
- Code: `python -m rescue_agent serve` never starts llama-server. Launchers start it only when a binary and a GGUF both exist, on `127.0.0.1:8080`, and they do not wait until it listens. `LlamaClient.available` is an HTTP probe; a failure is cached for 30 seconds. Chat then takes the offline path.
- Fix: Say answers require a running llama-server, not merely a GGUF file, and that a slow start still yields the checklist.

## 6. Low
- Doc: `README.md` (Vehicle: say “read the codes.”); `docs/OBD.md` (first sentences, and “Ask the agent to read the codes”).
- Claim: That phrase runs the OBD tools, and PC diagnostics do not import the optional module.
- Code: Offline routing only switches to `obd_ports` / `obd_read` / `obd_explain` for a DTC regex or for words such as “check engine”, “obd”, or “trouble code”. “read the codes” stays on the PC checklist. `agent.py` always imports `tools_obd` and registers those tools. The optional piece is the `obd` package, imported inside `obd_read`.
- Fix: Tell offline users to say “check engine light.” Say the in-repo OBD tools are always registered and that `requirements-obd.txt` is the optional import.

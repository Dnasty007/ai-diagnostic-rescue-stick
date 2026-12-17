# Hardware

## The stick

- 16 GB is the floor: a SystemRescue ISO is about 1.4 GB and the default model is about 2.33 GB.
- 32 GB leaves room for logs and a second ISO.
- USB 3 makes the model load faster. USB 2 works.

## The computer being diagnosed

- 8 GB of RAM is the target for `Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf` with a 4096-token context and GPU layers at 0.
- 16 GB is a comfortable place for a larger instruct GGUF. Put that file in `models/` and leave the default filename unset, or replace the file named in `rescue.json`.
- CPU inference is the default so a machine without a supported GPU still runs.
- The portable Windows path uses the embeddable interpreter from the builder, so the broken PC does not need Python installed.
- A full memory test belongs on the SystemRescue boot menu, before an operating system starts. The agent only reports how much RAM the running system sees.

## The vehicle adapter

- USB ELM327-style adapter, or another adapter supported by `python-obd`.
- It connects to the OBD-II port. That port is not the USB socket on the radio or the armrest.
- Ignition on, engine off, is enough for stored codes and module voltage. Rpm and coolant need the engine running, and the vehicle stays parked with the brake set.
- Bluetooth adapters are not the default path. Use USB so the stick stays off the host's paired-device list.

## What is pinned

`builder/manifest.json` names llama.cpp `b13382` CPU builds, CPython 3.12.10 embeddable for Windows, SystemRescue 13.03, and Ventoy 1.1.19. Update those on purpose. The builder checks SHA-256 for the llama.cpp archives and for the default GGUF.

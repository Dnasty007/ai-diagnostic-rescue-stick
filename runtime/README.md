# Runtime

The Windows builder can place two things here:

- `runtime/python/python.exe` from the official embeddable CPython zip. The builder checks the zip SHA-256 before extraction and rewrites `python*._pth` with the zip name, `.`, and `..\..`. It does not enable site imports. The Windows launcher starts Python with `-s -B`.
- Optional diagnostic programs that are not part of Windows, such as `smartctl.exe`, go in `runtime/tools/`. The agent looks there after the system directories and does not search `PATH`.
- `runtime/llama/.../llama-server.exe` from the llama.cpp CPU build named in `builder/manifest.json`.

Linux and macOS use the system `python3` and a `llama-server` binary extracted under `runtime/`. The Ubuntu llama.cpp build is the one pinned in the manifest. It may refuse to start inside SystemRescue when the C library does not match. The agent still serves the read-only checklist without it.

The launcher looks for a file named `llama-server` or `llama-server.exe` under this directory. It starts it with GPU layers at 0 unless `rescue.json` says otherwise.

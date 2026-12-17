# Architecture

```text
browser (ui/index.html, 127.0.0.1:8765)
        |
        v
rescue_agent.server  ->  Agent
                            |-- Gate (read_only or guided, one pending confirmation)
                            |-- Audit (logs/actions.jsonl)
                            |-- tools_pc / tools_obd
                            |-- LlamaClient -> llama-server on 127.0.0.1:8080
```

The model replies with one JSON object: a tool request or a final message. That object has to be the entire reply. Native tool-call fields are accepted when llama.cpp sends them. Prose, a fenced block with trailing text, or a tool object nested inside another value is shown to the person as the answer.

Read tools run at once, up to four rounds. `filesystem_check` and `filesystem_repair` are write tools: they validate the device, require an unmounted volume and a stable disk id, record a proposal, and return. `POST /api/confirm` runs the command only when the typed text matches that disk id, the id still resolves to the same volume, and the mode is still guided. A wrong typed value keeps the proposal. Cancel consumes it. Ten minutes consumes it too. `/api/status` does not return the confirmation id.

`open_agent` identifies the physical disk that contains `RESCUE_ROOT`. On Windows it groups every drive letter on that disk. On Linux it accepts a raw `sd`, `vd`, `nvme`, or `mmc` node from `findmnt` and `lsblk`. An overlay, mapper, loop, or failed lookup refuses checks and repairs.

The Windows launcher prefers `runtime/python/python.exe` so a PC without Python can still start the stick. Linux and macOS use `python3` on the host or in SystemRescue. llama-server is optional. Without it, `chat` runs the offline checklist.

## Trust boundary

The model may choose a tool name and scalar arguments. It may not choose the executable, the flags, or a path outside the patterns in `devices.py`. PowerShell scripts used for disk and event listing are constants in `tools_pc.py`.

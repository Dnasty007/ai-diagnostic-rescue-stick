# Config and logging

## High — model URL is not pinned to this computer

`rescue_agent/config.py:42`, `rescue_agent/llm.py:53-61`, `rescue_agent/agent.py:226-227`, `launch/windows/RescueStick.ps1:56-64`, `launch/rescue-stick.sh:40-42`

`RESCUE_LLM_BASE` overrides `rescue.json` `llm_base`, and neither is checked. `LlamaClient` appends `/chat/completions` and `urlopen`s it. The body is the system prompt, the user chat, and tool results (disk lists, kernel and event text, bcdedit, SMART). `urllib` follows redirects, so a 307/308 sends that body off-box even if the configured host was loopback. `file://` is also accepted.

The launchers treat any HTTP 200 from `http://127.0.0.1:8080/v1/models` as the local model and then skip starting llama-server. Whatever is already bound to port 8080 on the PC being rescued receives the chat and its replies become tool decisions. `/api/status` echoes `base_url` (`rescue_agent/agent.py:54`), including userinfo if a password was put in the URL.

Fix: allow only `http` with a resolved loopback address, no userinfo, and no redirects. Refuse any other `RESCUE_LLM_BASE` or `llm_base`. Have the launcher start its own server on a known port, or require a response that only this stick's llama-server would return, and clear `RESCUE_LLM_BASE` before start.

## Medium — bind host can leave loopback

`rescue_agent/config.py:43`, `rescue_agent/server.py:17-22`, `launch/windows/RescueStick.ps1:75`, `launch/rescue-stick.sh:50`

`RESCUE_BIND` overrides `rescue.json` `bind`. `assert_local_bind` allows only the exact strings `127.0.0.1`, `localhost`, and `::1`. It does not resolve them, so a hosts-file entry for `localhost` is treated as local. `RESCUE_ALLOW_LAN=1` then accepts any other string, including `0.0.0.0` and `::`. The HTTP API has no authentication: `/api/mode`, `/api/chat`, and `/api/confirm` can switch to guided mode and approve a repair. The proposal response includes the device name the confirmation must match.

Neither launcher clears `RESCUE_BIND` or `RESCUE_ALLOW_LAN`. Both tell the operator the UI is `http://127.0.0.1:<port>/` even when the process is listening on every interface.

Fix: resolve the bind address and require a loopback result. Keep `0.0.0.0` and `::` refused unless a separate explicit flag is set. Unset `RESCUE_BIND` and `RESCUE_ALLOW_LAN` in the launchers and print `config.host` and the real port. If LAN bind stays, require a token on the API, especially `/api/confirm`.

## Low — integer config crashes startup

`rescue_agent/config.py:40-46`, `launch/windows/RescueStick.ps1:45-50`

`load_config` does `int(...)` on `RESCUE_PORT`, `RESCUE_CONTEXT`, `RESCUE_GPU_LAYERS`, and the same `rescue.json` fields, with no handler. `main` does not catch it. `RESCUE_PORT=abc`, `"port": "8765abc"`, or a non-number such as `{}` raises `ValueError` or `TypeError` and the process exits with a traceback. A parsed port outside `0..65535` then dies later with `OverflowError` inside `bind`. The PowerShell launcher uses `[int]` on `RESCUE_CONTEXT`, `RESCUE_GPU_LAYERS`, and the JSON fields under `$ErrorActionPreference = "Stop"`, so the same bad value aborts the launcher before the agent starts. `json.loads` of a missing or non-object `rescue.json` (`null`, `[]`) is also uncaught (`AttributeError` on `.get`).

Fix: accept only base-10 integers, reject booleans, and check ranges (port `1..65535`, context `>= 1`, gpu layers `>= 0`). On failure print one line and exit 2. Use the same checks in the PowerShell casts.

## Checked, not filed

Chat text is not written to `logs/actions.jsonl`. Rows are tool name, mode, a 500-character summary, and the repair preview. Successful tool `data` (event text, kernel lines, bcdedit, SMART) stays out of the file. `rescue_agent/audit.py:19` uses `json.dumps`, which escapes newlines, so a summary cannot add a second log line. Failure summaries can include stderr; that text is not the transcript. No separate log-injection defect.

# Agent loop

## High — a failed turn reruns tools and hides the error
`rescue_agent/agent.py:81`

What is wrong: `chat` appends the user text (`74`), then `except Exception` marks the model down and returns `_offline` (`81-86`). `_loop` may already have called `tool.run` and stored those results (`168-179`). `_offline` runs its checklist with `tool.run` again (`208-212`) and the first trace is thrown away. `LlamaClient.chat` also calls `mark_down` (`llm.py:63-65`); `available` then stays false for 30 seconds (`llm.py:35-38`).

Why it matters: A drop on a later round runs `list_disks` or `obd_read` twice. The reply always says the local model is not running, including when the exception came from `preview` or from formatting a result, not from a dead model. The first readings stay in `history` and are missing from the response.

Fix: Remember the history length before `_loop` and roll back on failure. If any tool already ran, return that trace and the error. Do not start the checklist. Call `mark_down` only for a failed model connection.

## Medium — history grows, and the same reading is stored twice
`rescue_agent/agent.py:44`

What is wrong: `self.history` is append-only (`74`, `142`, `172`, `179`, `188`, `223`, `88`, `128`). Nothing deletes from it. `_messages` sends only the last 12 (`227`), which does not shrink the list. Each read result is another `user` turn of up to 8000 characters (`179`, `281-289`). `_explain` appends the full summary as a user turn (`188`). When the model does not return a final answer, `confirm` stores `Confirmed …` plus that same summary (`183`, `128`). The exception path above keeps the loop's tool turns and then appends the checklist, which repeats them (`218-223`).

Why it matters: The model window fills with synthetic user turns, so the person's question drops out of the last 12 messages while every old dump stays in memory for the life of the process.

Fix: Cap `self.history` to the same window sent to the model. Store tool output in its own role and cap each entry. Append the explain text once, not as both a fake user turn and the assistant note.

## Medium — explain asks a tool-using model not to call a tool
`rescue_agent/agent.py:188`

What is wrong: After a confirmed write, `_explain` appends "Do not request another tool" and calls `llm.chat(self._messages())`. That call still uses `_system()` (`226-236`), which lists `filesystem_repair` as WRITE and tells the model to reply with a tool JSON object. A tool action is not run (`190-194`). The prompt stays in `history`. A bare `except` (`192`) swallows a model error, and `confirm` still appends the fallback note (`128`).

Why it matters: This step does not execute a second write. It does leave a new user turn in the transcript that later `_loop` calls see, with write tools still offered. An explain failure is also hidden, so it looks like a normal confirmation.

Fix: Explain from a separate message list that has no tool catalog and is not appended first. If the reply is a tool action, or the call throws, discard that turn and return the plain note.

## Low — a refused read is hidden, then the loop claims it gathered readings
`rescue_agent/agent.py:171`

What is wrong: `ValueError` on a read tool is written only into history, then the loop `continue`s (`171-173`). It is not added to `trace`. After four rounds `_loop` still returns "I gathered these readings and stopped so I would not keep running tools." (`180`), even when `trace` is empty.

Why it matters: The UI can show a successful stop and no trace. The person never sees the refusal.

Fix: Add the refusal to `trace` and return it. Use the stop sentence only when a tool result was actually recorded.

## Low — guided is not checked again at the write
`rescue_agent/agent.py:103`

What is wrong: `confirm` checks `gate.mode == "guided"`, then `take`s and `tool.run`s (`103-111`). `Gate.set_mode("read_only")` clears `_pending` (`safety.py:38-39`), so a flip that lands before `take` raises `Gone` and does not run. Nothing checks the mode again on the local proposal. `RescueHTTPServer` is a `ThreadingHTTPServer` (`server.py:98`) and `Gate` has no lock.

Why it matters: A flip to read-only that arrives after `take` returns still runs `filesystem_repair`. A flip that finishes before `confirm` starts does not, because the proposal is already gone.

Fix: Hold one lock from the mode check through `take`. Read the mode again immediately before `tool.run`, and do not run if it is no longer guided.

## Checked, not a current defect
Write tools do not run inside the read loop. `tool.writes` returns before `tool.run` (`144-167`). The offline plan is `host_summary`, `list_disks`, `memory_summary`, `filesystem_usage`, `kernel_log`, and `repair_tools_present` (`205`), or `obd_ports`, `obd_read`, and `obd_explain` (`201-203`). All of those are `writes=False`. `repair_tools_present` only checks `PATH` (`tools_pc.py:271-277`). `_offline` does not test `tool.writes` before `run` (`208-212`); that is safe only while this plan stays read-only.

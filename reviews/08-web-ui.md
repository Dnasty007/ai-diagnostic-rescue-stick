# Web UI

No XSS sink. Reply, trace, reason, device, pill text, and errors go through `textContent` (`ui/index.html:128`, `ui/index.html:135`, `ui/index.html:147`). Nothing assigns `innerHTML`.

## High — confirm button can submit a stale id

`ui/index.html:160`, `ui/index.html:181`, `ui/index.html:211`, `ui/index.html:215-229`, `ui/index.html:241`. API: `rescue_agent/agent.py:59`, `rescue_agent/agent.py:137`, `rescue_agent/agent.py:180`, `rescue_agent/agent.py:239`.

`status.pending` is the gate’s current proposal. `chat`’s `pending` is only a proposal created on that turn; a final answer or a read-only turn sends `null` while the gate still holds the previous id. The page treats those the same.

`refresh` copies `status.pending` only when the local `pending` variable is null, and never clears or replaces the card when the id differs or the gate is empty. `send` always calls `showPending(body.pending)`, so a later chat with `pending: null` hides a still-live confirm and wipes the typed name. A slow `/api/status` that started before a clear (read-only switch, cancel, or that chat) can then pass `status.pending && !pending` and put the old id back on screen. Approve posts that `pending.id` (`ui/index.html:222`) with no second look at the gate. The server rejects a replaced id (`Gone`), but the `!response.ok` path returns without clearing the card, so later polls will not install the live id. The button keeps firing the dead one, and the real proposal stays off screen. Success and cancel call `showPending(null)` after `await` without checking that `pending.id` is still the id that was sent, so an in-flight confirm dismisses a newer card. Approve and Deny stay enabled, so two clicks can both post.

Fix: keep the id on the button when the card is rendered; ignore stale responses; adopt `status.pending` whenever its id differs, and clear the card when status says null. Do not treat a chat `pending: null` as “gate empty.” Disable both buttons until the confirm request finishes.

## High — mode switch races

`ui/index.html:153-161`, `ui/index.html:197-212`, `ui/index.html:246`. API: `rescue_agent/agent.py:62-66` (the mode POST already returns a full status).

The label is whatever `/api/status` arrived last. The click ignores the label, GETs status again, and posts the opposite mode. Nothing disables the button or drops out-of-order GETs, and `setInterval(refresh, 15000)` plus the extra `refresh()` after the POST can overlap. A status response that left before the POST can paint “read only” and “Switch to guided mode” after the server is already guided. The next click then toggles from the fresh GET, not from the label: a stale “Switch to guided” click silently posts `read_only` (no dialog), or a stale “Switch to read-only” click posts `guided`. While the pill is wrong, a chat can still return a write confirm, so the header says read-only next to a real repair prompt. Chat and confirm responses include `mode` and are ignored.

Fix: send an explicit target mode, apply the POST body, ignore older status responses (sequence number), and disable the button until that POST finishes.

## Medium — failures never reach the log

`ui/index.html:153-161`, `ui/index.html:163-173`, `ui/index.html:197-198`, `ui/index.html:229-230`. API: `rescue_agent/agent.py:126-129`, `rescue_agent/server.py:65-70`.

`send` shows `body.error` only when `fetch` returns and `response.ok` is false. A dropped connection or bad JSON rejects the promise after the user line is already on screen, with no agent line. `refresh` never checks `response.ok` and has no `catch`; a down server or an `{"error":...}` body throws on `status.llm` and the pills stay stale, which feeds the mode race. The mode click’s status GET has the same hole (the POST’s `!response.ok` path does report `body.error`). Approve’s success path adds `body.reply` only. Confirm’s payload also has `trace` (`tool`, `ok`, `summary`); chat renders that, confirm does not. `_explain` may replace the tool summary with model text, so a failed `filesystem_repair` (`trace[0].ok === false`) never appears.

Fix: wrap each `fetch` in `try/catch` and append `body.error` or a network line. On confirm, render `trace` the same way `send` does. On status failure, leave the last good pills and show the error.

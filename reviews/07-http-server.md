# HTTP server

`assert_local_bind` (`server.py` 17–22) allows only `127.0.0.1`, `localhost`, and `::1`, unless `RESCUE_ALLOW_LAN` is exactly `1`. `__main__.py` 37–43 checks that again before `serve`. Paths are exact (`/` , `/index.html`, three POST routes). The UI file is not built from the URL, so there is no traversal. `GET /api/confirm` does not run a repair. Unknown methods hit the stdlib 501 and never call the agent.

## High — any browser origin can call confirm

`server.py` 39–63. No `Host` or `Origin` check. `Content-Type` is ignored.

`GET /api/status` returns the pending id, device, and preview with no secret. `POST /api/confirm` runs the write when `approve` is true and `typed` equals that device (`agent.py` 99–111). `POST /api/mode` and `POST /api/chat` are the same open POST.

A page loaded as `http://attacker:8765/` can DNS-rebind that name to `127.0.0.1`. The browser still treats it as the same origin, so the script can read status and POST confirm. The `Host` is the attacker name; this server accepts it. A cross-origin `POST` with `Content-Type: text/plain` is not preflighted, and the body is still parsed as JSON. Blind CSRF fails because the id is `token_hex(4)`, but the id is not secret once status is readable. Chrome may prompt before a public page touches loopback. That prompt is uneven across browsers and is not a check this process makes. After a rebind, or from any client that can already read status, guided `fsck -y` / `chkdsk /f` runs without the person typing the name.

Fix: on every request, reject a `Host` other than `127.0.0.1`, `localhost`, or `[::1]` with this port. If `Origin` is present, require `http://127.0.0.1:<port>` (and the localhost / `[::1]` forms). Do that before `chat`, `set_mode`, or `confirm`. Keep refusing a missing or non-JSON body.

## Medium — the real page can be framed into confirm

`server.py` 85–92. Responses set `Cache-Control` only. There is no `X-Frame-Options` or `Content-Security-Policy: frame-ancestors 'none'`.

`ui/index.html` 215–223 posts `/api/confirm` with the pending id and the text field. A pending card is `display` block (`index.html` 139–150). Another site can iframe `http://127.0.0.1:8765/`, line the field and Approve button up under its own prompt, and take the keystrokes and the click. The POST then comes from the legitimate origin, so an `Origin` allowlist still permits it. The typed name never leaves the framed page.

Fix: send `X-Frame-Options: DENY` and `Content-Security-Policy: frame-ancestors 'none'` on the HTML and the JSON.

## Medium — a negative Content-Length skips the size cap

`server.py` 72–76. `MAX_BODY` is 65536, but only `length > MAX_BODY` is rejected. `Content-Length: -1` is `-1`, and `rfile.read(-1)` reads until the client closes. Nothing sets a socket timeout (`timeout` stays `None`). One connection can hold a thread and grow memory without a 400.

Fix: reject `length < 0` or `length > MAX_BODY` before reading. Read only that many bytes. Set a short server timeout so a stalled body cannot sit forever.

## Low — parse errors are returned as text

`server.py` 65–66. Every `ValueError` becomes `{"error": str(exc)}`. `int()` on a bad `Content-Length` (`server.py` 73) therefore returns Python’s `invalid literal for int()...` message, including the header. `raw.decode("utf-8")` (`server.py` 78) raises `UnicodeDecodeError`, which is a `ValueError`, so that text is returned too. `JSONDecodeError` is replaced with a fixed sentence; these two are not. A mismatched confirm also echoes the device (`agent.py` 102). That string is already on `/api/status`, so it is not a second secret, but it shows the handler is not using a fixed client message.

Fix: catch bad length, bad UTF-8, and bad JSON in `_read_json` and reply with the same fixed 400. Keep the short confirm sentence if the UI needs it; do not pass `str(exc)` through for parse failures. `do_GET` has no `except` (`server.py` 30–42); an unexpected error is a stderr traceback from `handle_error`, not a JSON body. Fold it into the same generic 500 as POST.

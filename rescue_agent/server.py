"""Local web UI and JSON API. Listens on this computer only unless explicitly allowed."""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

from rescue_agent.agent import Agent
from rescue_agent.safety import Gone

MAX_BODY = 65536


def assert_local_bind(host: str) -> None:
    if host in {"127.0.0.1", "localhost", "::1"}:
        return
    if os.environ.get("RESCUE_ALLOW_LAN") == "1":
        return
    raise ValueError("Refusing to listen beyond this computer. Set RESCUE_ALLOW_LAN=1 only on a network you trust.")


def handler_factory(agent: Agent, ui_path):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args) -> None:
            return

        def do_GET(self) -> None:
            if not self._local_client():
                return
            path = urlparse(self.path).path
            if path in {"/", "/index.html"}:
                if not ui_path.is_file():
                    self._send(500, {"error": "The UI file is missing."})
                    return
                body = ui_path.read_bytes()
                self._send(200, body=body, content_type="text/html; charset=utf-8")
                return
            if path == "/api/status":
                self._send(200, agent.status())
                return
            self._send(404, {"error": "Not found."})

        def do_POST(self) -> None:
            if not self._local_client():
                return
            path = urlparse(self.path).path
            try:
                payload = self._read_json()
                if path == "/api/chat":
                    self._send(200, agent.chat(str(payload.get("message", ""))))
                    return
                if path == "/api/confirm":
                    self._send(
                        200,
                        agent.confirm(
                            str(payload.get("id", "")),
                            bool(payload.get("approve")),
                            str(payload.get("typed", "")),
                        ),
                    )
                    return
                if path == "/api/mode":
                    self._send(200, agent.set_mode(str(payload.get("mode", ""))))
                    return
                self._send(404, {"error": "Not found."})
            except ValueError as exc:
                self._send(400, {"error": str(exc)})
            except Gone as exc:
                self._send(404, {"error": str(exc)})
            except Exception:
                self._send(500, {"error": "The request failed."})

        def _local_client(self) -> bool:
            port = self.server.server_address[1]
            host = (self.headers.get("Host") or "").strip().lower()
            allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
            if host not in allowed_hosts:
                self._send(400, {"error": "Refusing a request that did not come from this computer."})
                return False
            origin = (self.headers.get("Origin") or "").strip().rstrip("/")
            if origin:
                allowed_origins = {f"http://127.0.0.1:{port}", f"http://localhost:{port}", f"http://[::1]:{port}"}
                if origin.lower() not in allowed_origins:
                    self._send(400, {"error": "Refusing a request from another site."})
                    return False
            return True

        def _read_json(self) -> dict:
            length = int(self.headers.get("Content-Length") or 0)
            if length > MAX_BODY:
                raise ValueError("That request is too large.")
            raw = self.rfile.read(length) if length else b"{}"
            try:
                data = json.loads(raw.decode("utf-8"))
            except json.JSONDecodeError as exc:
                raise ValueError("The request was not valid JSON.") from exc
            if not isinstance(data, dict):
                raise ValueError("The request must be a JSON object.")
            return data

        def _send(self, code: int, obj=None, body: bytes | None = None, content_type: str = "application/json; charset=utf-8") -> None:
            if body is None:
                body = json.dumps(obj).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

    return Handler


class RescueHTTPServer(ThreadingHTTPServer):
    allow_reuse_address = True
    daemon_threads = True


def serve(agent: Agent, host: str, port: int) -> None:
    assert_local_bind(host)
    httpd = RescueHTTPServer((host, port), handler_factory(agent, agent.config.ui_path))
    print(f"Rescue stick UI: http://{host}:{httpd.server_address[1]}/", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.", flush=True)
    finally:
        httpd.server_close()


def serve_background(agent: Agent, host: str = "127.0.0.1", port: int = 0):
    assert_local_bind(host)
    httpd = RescueHTTPServer((host, port), handler_factory(agent, agent.config.ui_path))
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd

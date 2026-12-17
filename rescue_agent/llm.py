"""Talk to a llama.cpp server, or to a scripted stand-in during tests."""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request


class ScriptedLLM:
    """Return canned replies. Used by tests and by the offline demo."""

    def __init__(self, script: list[dict] | None = None) -> None:
        self.script = list(script or [])
        self.seen: list[list[dict]] = []

    def available(self) -> tuple[bool, str]:
        return True, "scripted"

    def chat(self, messages: list[dict]) -> dict:
        self.seen.append(messages)
        if not self.script:
            return {"content": '{"type":"final","message":"No further scripted reply."}', "tool_calls": []}
        item = dict(self.script.pop(0))
        item.setdefault("tool_calls", [])
        return item


class LlamaClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self._cache: tuple[float, bool, str] | None = None

    def available(self) -> tuple[bool, str]:
        now = time.time()
        if self._cache and now - self._cache[0] < 30:
            return self._cache[1], self._cache[2]
        ok, detail = self._probe()
        self._cache = (now, ok, detail)
        return ok, detail

    def mark_down(self, detail: str) -> None:
        self._cache = (time.time(), False, detail)

    def chat(self, messages: list[dict]) -> dict:
        payload = {
            "model": "local",
            "messages": messages,
            "temperature": 0.2,
            "max_tokens": 700,
        }
        url = self.base_url + "/chat/completions"
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=180) as response:
                body = json.loads(response.read().decode("utf-8"))
        except Exception as exc:
            self.mark_down(str(exc))
            raise
        message = ((body.get("choices") or [{}])[0].get("message") or {})
        calls = []
        for call in message.get("tool_calls") or []:
            function = call.get("function") or {}
            arguments = function.get("arguments") or {}
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    arguments = {}
            calls.append({"name": function.get("name") or "", "arguments": arguments})
        return {"content": message.get("content") or "", "tool_calls": calls}

    def _probe(self) -> tuple[bool, str]:
        url = self.base_url + "/models"
        request = urllib.request.Request(url, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=2) as response:
                if 200 <= response.status < 300:
                    return True, "up"
                return False, f"HTTP {response.status}"
        except urllib.error.URLError as exc:
            return False, str(exc.reason)
        except Exception as exc:
            return False, str(exc)

"""Append-only action log. Conversation text is not written here."""

from __future__ import annotations

import json
import time
from pathlib import Path


class Audit:
    def __init__(self, path: Path) -> None:
        self.path = path

    def write(self, event: dict) -> None:
        row = {"ts": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), **event}
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, default=str) + "\n")
        except OSError:
            return

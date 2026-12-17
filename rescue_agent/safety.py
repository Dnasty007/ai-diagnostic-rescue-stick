"""Confirmation gate. Read-only is the default. A write runs once, after a typed approval."""

from __future__ import annotations

import secrets
import time
from dataclasses import dataclass


MODES = ("read_only", "guided")
CONFIRM_TTL_SECONDS = 600


class Gone(Exception):
    """The confirmation id is unknown, used, or expired."""


@dataclass
class Proposal:
    id: str
    tool: str
    arguments: dict
    preview: list[str]
    reason: str
    created: float
    identity: str | None = None


class Gate:
    def __init__(self, mode: str = "read_only") -> None:
        self.mode = "read_only"
        self._pending: dict[str, Proposal] = {}
        self.set_mode(mode)

    def set_mode(self, mode: str) -> str:
        if mode not in MODES:
            raise ValueError("Mode must be read_only or guided.")
        self.mode = mode
        if mode == "read_only":
            self._pending.clear()
        return self.mode

    def current(self) -> Proposal | None:
        self._drop_expired()
        if not self._pending:
            return None
        return next(iter(self._pending.values()))

    def propose(
        self,
        tool: str,
        arguments: dict,
        preview: list[str],
        reason: str,
        identity: str | None = None,
    ) -> Proposal:
        if self.mode != "guided":
            raise ValueError("Read-only mode is on. Switch to guided mode before a change can be proposed.")
        self._pending.clear()
        proposal = Proposal(
            id=secrets.token_hex(4),
            tool=tool,
            arguments=dict(arguments),
            preview=list(preview),
            reason=reason,
            created=time.time(),
            identity=identity,
        )
        self._pending[proposal.id] = proposal
        return proposal

    def peek(self, proposal_id: str) -> Proposal:
        self._drop_expired()
        item = self._pending.get(proposal_id)
        if item is None:
            raise Gone("That confirmation is gone, expired, or already used.")
        return item

    def take(self, proposal_id: str) -> Proposal:
        item = self.peek(proposal_id)
        del self._pending[proposal_id]
        return item

    def _drop_expired(self) -> None:
        now = time.time()
        dead = [key for key, item in self._pending.items() if now - item.created > CONFIRM_TTL_SECONDS]
        for key in dead:
            del self._pending[key]


def proposal_dict(item: Proposal | None) -> dict | None:
    if item is None:
        return None
    return {
        "id": item.id,
        "tool": item.tool,
        "arguments": item.arguments,
        "preview": item.preview,
        "reason": item.reason,
        "identity": item.identity,
    }


def public_pending(item: Proposal | None) -> dict | None:
    """Status view. The confirmation id and the disk id stay off this object."""
    if item is None:
        return None
    return {"waiting": True, "tool": item.tool}

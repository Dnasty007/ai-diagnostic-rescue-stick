"""Diagnostic loop. Read tools run immediately. Write tools stop for a typed confirmation."""

from __future__ import annotations

import json
import re
from pathlib import Path

from rescue_agent import __version__
from rescue_agent.audit import Audit
from rescue_agent.config import Config
from rescue_agent.llm import LlamaClient
from rescue_agent.devices import check_volume
from rescue_agent.proc import run_allowed
from rescue_agent.protect import stick_guard
from rescue_agent.protocol import action_from_llm, seal_tool_text, strip_think
from rescue_agent.safety import Gone, Gate, proposal_dict, public_pending
from rescue_agent.tools_obd import obd_library_installed, obd_tools
from rescue_agent.tools_pc import Context, Tool, host_kind, pc_tools

CODE_IN_TEXT = re.compile(r"\b[PCBU][0-3][0-9A-F]{3}\b", re.IGNORECASE)
VEHICLE_WORDS = ("obd", "engine light", "check engine", "truck", "alternator", "dtc", "trouble code")
DEFAULT_PROMPT = (
    "You are the diagnostic engineer on the AI Diagnostic Rescue Stick. "
    "Reply with one JSON object: "
    '{"type":"tool","name":"host_summary","arguments":{}} or '
    '{"type":"final","message":"..."}. '
    "Do not claim a repair ran unless a tool result says so.\n"
    "Tools:\n{tools}\nMode: {mode}\n"
)


def build_tools(ctx: Context) -> dict[str, Tool]:
    tools = pc_tools(ctx) + obd_tools(ctx)
    return {tool.name: tool for tool in tools}


class Agent:
    def __init__(self, config: Config, llm, tools: dict[str, Tool], gate: Gate, audit: Audit, ctx: Context | None = None) -> None:
        self.config = config
        self.llm = llm
        self.tools = tools
        self.gate = gate
        self.audit = audit
        self.ctx = ctx
        self.host = host_kind()
        self.history: list[dict] = []
        self.max_rounds = 4

    def status(self) -> dict:
        ok, detail = self.llm.available()
        return {
            "name": "AI Diagnostic Rescue Stick",
            "version": __version__,
            "mode": self.gate.mode,
            "host": host_kind(),
            "llm": {"ok": ok, "detail": detail, "base_url": self.config.llm_base},
            "obd": {
                "library": obd_library_installed(),
                "note": "Read only. Codes are not cleared.",
            },
            "pending": public_pending(self.gate.current()),
        }

    def set_mode(self, mode: str) -> dict:
        previous = self.gate.mode
        self.gate.set_mode(mode)
        self.audit.write({"kind": "mode", "from": previous, "to": self.gate.mode})
        return self.status()

    def chat(self, text: str) -> dict:
        message = (text or "").strip()
        if not message:
            raise ValueError("Say what you want checked.")
        if len(message) > 4000:
            raise ValueError("That message is too long. Keep it under 4000 characters.")
        self.history.append({"role": "user", "content": message})
        ok, detail = self.llm.available()
        if not ok:
            return self._offline(message, detail)
        trace: list[dict] = []
        reply = ""
        pending = None
        try:
            reply, pending, trace = self._loop()
        except Exception as exc:
            if hasattr(self.llm, "mark_down"):
                self.llm.mark_down(str(exc))
            return self._offline(message, str(exc))
        if reply:
            self.history.append({"role": "assistant", "content": reply})
        return self._payload(reply, trace, pending)

    def confirm(self, proposal_id: str, approve: bool, typed: str) -> dict:
        item = self.gate.peek(proposal_id)
        if not approve:
            self.gate.take(proposal_id)
            self.audit.write({"kind": "confirm", "tool": item.tool, "approved": False, "mode": self.gate.mode})
            reply = "Cancelled. Nothing was changed."
            self.history.append({"role": "assistant", "content": reply})
            return self._payload(reply, [], None)
        device = str(item.arguments.get("device", ""))
        expected = item.identity or device or item.tool
        if (typed or "").strip() != expected:
            raise ValueError(f"Type {expected} exactly to approve. Nothing was changed.")
        tool = self.tools.get(item.tool)
        if tool is None or not tool.writes:
            raise ValueError("That action is no longer available.")
        if item.identity:
            current = tool.identity(item.arguments) if tool.identity else None
            if current != item.identity:
                raise ValueError("The disk identity changed since this was proposed. Nothing was changed.")
        if self.gate.mode != "guided":
            raise ValueError("Read-only mode is on. Nothing was changed.")
        tool.validate(item.arguments)
        self.gate.take(proposal_id)
        try:
            result = tool.run(item.arguments)
        except Exception as exc:
            result = {"ok": False, "summary": str(exc), "data": None}
        summary = _format_result(result)
        self.audit.write(
            {
                "kind": "tool",
                "tool": item.tool,
                "ok": result.get("ok"),
                "summary": str(result.get("summary", ""))[:500],
                "confirmed": True,
                "mode": self.gate.mode,
                "preview": item.preview,
            }
        )
        trace = [{"tool": item.tool, "ok": bool(result.get("ok")), "summary": str(result.get("summary", ""))[:500]}]
        reply = self._explain(item.tool, summary)
        self.history.append({"role": "assistant", "content": reply})
        return self._payload(reply, trace, None)

    def _loop(self) -> tuple[str, dict | None, list[dict]]:
        trace: list[dict] = []
        for _ in range(self.max_rounds):
            result = self.llm.chat(self._messages())
            action = action_from_llm(result)
            if action["type"] == "final":
                return strip_think(action["message"]), None, trace
            name = action["name"]
            args = action["arguments"]
            tool = self.tools.get(name)
            if tool is None:
                self.history.append({"role": "user", "content": f"Tool {name} is not available. Use only the listed tools or answer."})
                continue
            if tool.writes:
                try:
                    if "device" in args:
                        args = dict(args)
                        args["device"] = check_volume(str(args["device"]), self.host)
                    tool.validate(args)
                    identity = tool.identity(args) if tool.identity else None
                    if tool.identity and not identity:
                        return (
                            "This volume has no stable disk id, so nothing was proposed. Nothing was changed.",
                            None,
                            trace,
                        )
                except ValueError as exc:
                    reply = str(exc)
                    return reply, None, trace
                if self.gate.mode != "guided":
                    reply = (
                        f"{name} would change the machine. Read-only mode is on, so it was not proposed. "
                        "Switch to guided mode if you want to confirm that exact action."
                    )
                    return reply, None, trace
                preview = tool.preview(args) if tool.preview else []
                shown = identity or (args.get("device") if isinstance(args, dict) else "") or name
                reason = (
                    f"{name} will run only if you type the disk id. "
                    f"Command: {' '.join(preview)}. Disk id: {shown}"
                )
                proposal = self.gate.propose(name, args, preview, reason, identity=identity)
                self.audit.write({"kind": "propose", "tool": name, "preview": preview, "mode": self.gate.mode})
                reply = "I will not run this until you confirm.\n\n" + reason
                return reply, proposal_dict(proposal), trace
            try:
                tool.validate(args)
                output = tool.run(args)
            except ValueError as exc:
                self.history.append({"role": "user", "content": f"Tool {name} was refused: {exc}"})
                continue
            except Exception as exc:
                output = {"ok": False, "summary": str(exc), "data": None}
            summary = str(output.get("summary", ""))[:500]
            trace.append({"tool": name, "ok": bool(output.get("ok")), "summary": summary})
            self.audit.write({"kind": "tool", "tool": name, "ok": output.get("ok"), "summary": summary, "confirmed": False, "mode": self.gate.mode})
            self.history.append(
                {"role": "user", "content": seal_tool_text(f"Tool {name} result:\n{_format_result(output)}")}
            )
        return "I gathered these readings and stopped so I would not keep running tools.", None, trace

    def _explain(self, tool_name: str, summary: str) -> str:
        note = f"Confirmed {tool_name}.\n{summary}"
        try:
            ok, _detail = self.llm.available()
            if not ok:
                return note
            self.history.append(
                {
                    "role": "user",
                    "content": seal_tool_text(
                        "Explain this finished action in plain language. Do not request another tool.\n" + summary
                    ),
                }
            )
            action = action_from_llm(self.llm.chat(self._messages()))
            if action["type"] == "final" and action["message"].strip():
                return strip_think(action["message"])
        except Exception:
            return note
        return note

    def _offline(self, message: str, detail: str) -> dict:
        low = message.lower()
        code_match = CODE_IN_TEXT.search(message)
        vehicle = code_match is not None or any(word in low for word in VEHICLE_WORDS)
        if vehicle:
            plan = [("obd_ports", {}), ("obd_read", {})]
            if code_match:
                plan.append(("obd_explain", {"code": code_match.group(0).upper()}))
        else:
            plan = [(name, {}) for name in ("host_summary", "list_disks", "memory_summary", "filesystem_usage", "kernel_log", "repair_tools_present")]
        trace = []
        sections = []
        for name, args in plan:
            tool = self.tools[name]
            if tool.writes:
                sections.append(f"{name}: skipped. This tool can change a disk.")
                continue
            try:
                tool.validate(args)
                output = tool.run(args)
            except Exception as exc:
                output = {"ok": False, "summary": str(exc), "data": None}
            summary = str(output.get("summary", ""))[:500]
            trace.append({"tool": name, "ok": bool(output.get("ok")), "summary": summary})
            self.audit.write({"kind": "tool", "tool": name, "ok": output.get("ok"), "summary": summary, "confirmed": False, "mode": self.gate.mode, "offline": True})
            sections.append(f"{name}: {_reading(output)}")
        reply = (
            "The local model is not running, so this is a direct read-only checklist. "
            f"Model status: {detail}\n\n" + "\n\n".join(sections)
        )
        self.history.append({"role": "assistant", "content": reply})
        return self._payload(reply, trace, None)

    def _messages(self) -> list[dict]:
        return [{"role": "system", "content": self._system()}] + self.history[-12:]

    def _system(self) -> str:
        path = self.config.prompt_path
        text = path.read_text(encoding="utf-8") if path.is_file() else DEFAULT_PROMPT
        catalog = "\n".join(
            f"- {tool.name} ({'WRITE' if tool.writes else 'read'}): {tool.description}"
            for tool in self.tools.values()
        )
        return text.replace("{tools}", catalog).replace("{mode}", self.gate.mode)

    def _payload(self, reply: str, trace: list[dict], pending) -> dict:
        return {"reply": reply, "mode": self.gate.mode, "trace": trace, "pending": pending}


def open_agent(config: Config, llm=None) -> Agent:
    ctx = Context(
        host=host_kind(),
        guard=stick_guard(config.root),
        runner=run_allowed,
        root=config.root,
    )
    tools = build_tools(ctx)
    gate = Gate(config.mode if config.mode in ("read_only", "guided") else "read_only")
    audit = Audit(config.log_path)
    client = llm if llm is not None else LlamaClient(config.llm_base)
    return Agent(config, client, tools, gate, audit, ctx)


def find_model(root: Path, filename: str) -> Path | None:
    folder = root / "models"
    preferred = folder / filename
    if preferred.is_file():
        return preferred
    if not folder.is_dir():
        return None
    found = sorted(folder.glob("*.gguf"))
    return found[0] if found else None


def find_llama(root: Path) -> Path | None:
    runtime = root / "runtime"
    if not runtime.is_dir():
        return None
    for path in runtime.rglob("*"):
        if path.is_file() and path.name in {"llama-server", "llama-server.exe"}:
            return path
    return None


def format_trace_text(payload: dict) -> str:
    return json.dumps({"pending": payload.get("pending"), "trace": payload.get("trace")}, indent=2)


def _reading(result: dict) -> str:
    summary = str(result.get("summary") or "")
    data = result.get("data")
    if data is None:
        return summary
    body = json.dumps(data, indent=2, default=str)
    if len(body) > 1500:
        body = body[:1500] + "\n...trimmed..."
    return summary + "\n" + body


def _format_result(result: dict) -> str:
    summary = str(result.get("summary") or "")
    data = result.get("data")
    if data is None:
        text = summary
    else:
        text = summary + "\n" + json.dumps(data, indent=2, default=str)
    if len(text) > 8000:
        return text[:8000] + "\n...trimmed..."
    return text

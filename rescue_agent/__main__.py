"""Command line: serve, chat, status, paths."""

from __future__ import annotations

import argparse
import json
import sys

from rescue_agent.agent import find_llama, find_model, open_agent
from rescue_agent.config import load_config
from rescue_agent.server import assert_local_bind, serve


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="rescue_agent")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("serve", help="Start the local web UI")
    sub.add_parser("chat", help="Talk in this terminal")
    sub.add_parser("status", help="Print model, mode, and OBD library status")
    sub.add_parser("paths", help="Print the model file and llama-server binary, if present")
    args = parser.parse_args(argv)
    config = load_config()
    if args.cmd == "paths":
        model = find_model(config.root, config.model_filename)
        binary = find_llama(config.root)
        print(f"root={config.root}")
        print(f"model={model or 'NONE'}")
        print(f"llama={binary or 'NONE'}")
        print(f"context={config.context}")
        print(f"gpu_layers={config.gpu_layers}")
        print(f"port={config.port}")
        return 0
    agent = open_agent(config)
    if args.cmd == "status":
        print(json.dumps(agent.status(), indent=2))
        return 0
    if args.cmd == "serve":
        try:
            assert_local_bind(config.host)
        except ValueError as exc:
            print(str(exc), file=sys.stderr)
            return 2
        serve(agent, config.host, config.port)
        return 0
    _chat_loop(agent)
    return 0


def _chat_loop(agent) -> None:
    print("AI Diagnostic Rescue Stick. Read-only until you switch to guided mode. Type exit to stop.")
    while True:
        try:
            line = input("rescue> ")
        except EOFError:
            print()
            return
        if line.strip().lower() in {"exit", "quit"}:
            return
        try:
            payload = agent.chat(line)
        except ValueError as exc:
            print(exc)
            continue
        print(payload["reply"])
        pending = payload.get("pending")
        if not pending:
            continue
        print("Preview:", " ".join(pending.get("preview") or []))
        typed = input("Type the device exactly to approve, or no: ")
        try:
            done = agent.confirm(pending["id"], typed.strip().lower() not in {"", "no", "n"}, typed.strip())
        except ValueError as exc:
            print(exc)
            continue
        print(done["reply"])


if __name__ == "__main__":
    raise SystemExit(main())

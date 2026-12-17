"""Paths, mode, and the local model address."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Config:
    root: Path
    mode: str = "read_only"
    llm_base: str = "http://127.0.0.1:8080/v1"
    host: str = "127.0.0.1"
    port: int = 8765
    context: int = 4096
    gpu_layers: int = 0
    model_filename: str = "Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf"

    @property
    def log_path(self) -> Path:
        return self.root / "logs" / "actions.jsonl"

    @property
    def prompt_path(self) -> Path:
        return self.root / "rescue_agent" / "prompts" / "system.txt"

    @property
    def ui_path(self) -> Path:
        return self.root / "ui" / "index.html"


def load_config(root: Path | None = None) -> Config:
    chosen = Path(os.environ.get("RESCUE_ROOT") or root or Path.cwd()).resolve()
    data: dict = {}
    path = chosen / "rescue.json"
    if path.is_file():
        data = json.loads(path.read_text(encoding="utf-8"))
    mode = os.environ.get("RESCUE_MODE") or data.get("mode") or "read_only"
    llm_base = os.environ.get("RESCUE_LLM_BASE") or data.get("llm_base") or "http://127.0.0.1:8080/v1"
    host = os.environ.get("RESCUE_BIND") or data.get("bind") or "127.0.0.1"
    port = int(os.environ.get("RESCUE_PORT") or data.get("port") or 8765)
    context = int(os.environ.get("RESCUE_CONTEXT") or data.get("context") or 4096)
    gpu_layers = int(os.environ.get("RESCUE_GPU_LAYERS") or data.get("gpu_layers") or 0)
    model_filename = os.environ.get("RESCUE_MODEL_FILENAME") or data.get("model_filename") or (
        "Qwen_Qwen3-4B-Instruct-2507-Q4_K_M.gguf"
    )
    return Config(
        root=chosen,
        mode=mode,
        llm_base=llm_base,
        host=host,
        port=port,
        context=context,
        gpu_layers=gpu_layers,
        model_filename=model_filename,
    )

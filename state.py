from __future__ import annotations

import json
import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from dotenv import load_dotenv


@dataclass
class HarnessConfig:
    model: str
    max_tokens: int = 8000
    permission_default: str = "ask_on_write_bash"
    provider: str = "anthropic"
    raw: dict[str, Any] | None = None


class HarnessState:
    def __init__(self, workspace: Path | None = None):
        self.workspace = (workspace or Path.cwd()).resolve()
        self.root = self.workspace / ".harness"
        self.sessions_dir = self.root / "sessions"
        self.memory_dir = self.root / "memory"
        self.tasks_dir = self.root / "tasks"
        self.logs_dir = self.root / "logs"
        self.skills_dir = self.root / "skills"

    def ensure(self) -> None:
        for directory in (
            self.root,
            self.sessions_dir,
            self.memory_dir,
            self.tasks_dir,
            self.logs_dir,
            self.skills_dir,
        ):
            directory.mkdir(parents=True, exist_ok=True)

    @property
    def config_path(self) -> Path:
        return self.root / "config.yaml"

    def load_config(self, model_override: str | None = None) -> HarnessConfig:
        load_dotenv(self.workspace / ".env", override=False)
        raw: dict[str, Any] = {}
        if self.config_path.exists():
            loaded = yaml.safe_load(self.config_path.read_text()) or {}
            if isinstance(loaded, dict):
                raw = loaded
        model = (
            model_override
            or str(raw.get("model") or "")
            or os.getenv("MODEL_ID")
            or "claude-sonnet-4-6"
        )
        provider = (
            str(raw.get("provider") or "")
            or os.getenv("MODEL_PROVIDER")
            or ("openai" if os.getenv("OPENAI_BASE_URL") or os.getenv("LLAMA_CPP_BASE_URL") else "anthropic")
        )
        return HarnessConfig(
            model=model,
            max_tokens=int(raw.get("max_tokens", 8000)),
            permission_default=str(
                raw.get("permission_default", "ask_on_write_bash")
            ),
            provider=provider,
            raw=raw,
        )

    def new_session_id(self) -> str:
        return f"{int(time.time())}-{uuid.uuid4().hex[:8]}"

    def session_path(self, session_id: str) -> Path:
        return self.sessions_dir / f"{session_id}.jsonl"

    def list_sessions(self) -> list[str]:
        if not self.sessions_dir.exists():
            return []
        return sorted(path.stem for path in self.sessions_dir.glob("*.jsonl"))

    def append_session_event(self, session_id: str, event: dict[str, Any]) -> None:
        self.ensure()
        event = {"ts": time.time(), **event}
        with self.session_path(session_id).open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")

    def load_messages(self, session_id: str) -> list[dict[str, Any]]:
        path = self.session_path(session_id)
        if not path.exists():
            raise FileNotFoundError(f"Session not found: {session_id}")
        messages: list[dict[str, Any]] = []
        for line in path.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            event = json.loads(line)
            if event.get("event") == "message":
                messages.append(event["message"])
        return messages

    def log_audit(self, event: dict[str, Any]) -> None:
        self.ensure()
        path = self.logs_dir / "audit.jsonl"
        with path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps({"ts": time.time(), **event}, ensure_ascii=False) + "\n")

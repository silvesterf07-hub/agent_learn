from __future__ import annotations

import difflib
import glob as glob_lib
import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from .memory import MemoryStore
from .skills import SkillRegistry
from .state import HarnessState


ToolHandler = Callable[..., str]


@dataclass
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    handler: ToolHandler

    def spec(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": self.input_schema,
        }


class ToolRegistry:
    def __init__(self):
        self._tools: dict[str, Tool] = {}

    def register(self, tool: Tool) -> None:
        self._tools[tool.name] = tool

    def specs(self) -> list[dict[str, Any]]:
        return [tool.spec() for tool in self._tools.values()]

    def call(self, name: str, args: dict[str, Any]) -> str:
        tool = self._tools.get(name)
        if not tool:
            return f"Unknown tool: {name}"
        try:
            return str(tool.handler(**(args or {})))
        except TypeError as exc:
            return f"Error: {exc}"
        except Exception as exc:
            return f"Error: {exc}"

    def names(self) -> list[str]:
        return sorted(self._tools.keys())


class WorkspaceTools:
    def __init__(
        self,
        state: HarnessState,
        skills: SkillRegistry,
        memory: MemoryStore,
    ):
        self.state = state
        self.skills = skills
        self.memory = memory
        self.todos: list[dict[str, str]] = []

    def safe_path(self, path: str) -> Path:
        resolved = (self.state.workspace / path).resolve()
        if not resolved.is_relative_to(self.state.workspace):
            raise ValueError(f"Path escapes workspace: {path}")
        return resolved

    def read_file(self, path: str, limit: int | None = None, offset: int = 0) -> str:
        lines = self.safe_path(path).read_text(encoding="utf-8").splitlines()
        start = max(int(offset or 0), 0)
        selected = lines[start:]
        if limit is not None and int(limit) < len(selected):
            selected = selected[: int(limit)] + [
                f"... ({len(selected) - int(limit)} more lines)"
            ]
        return "\n".join(selected)

    def write_file(self, path: str, content: str) -> str:
        target = self.safe_path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"Wrote {len(content)} bytes to {path}"

    def edit_file(self, path: str, old_text: str, new_text: str) -> str:
        target = self.safe_path(path)
        text = target.read_text(encoding="utf-8")
        if old_text not in text:
            return f"Error: text not found in {path}"
        target.write_text(text.replace(old_text, new_text, 1), encoding="utf-8")
        return f"Edited {path}"

    def glob(self, pattern: str) -> str:
        matches = []
        for match in glob_lib.glob(pattern, root_dir=self.state.workspace, recursive=True):
            path = (self.state.workspace / match).resolve()
            if path.is_relative_to(self.state.workspace):
                matches.append(match)
        return "\n".join(sorted(matches)) if matches else "(no matches)"

    def bash(self, command: str) -> str:
        result = subprocess.run(
            command,
            shell=True,
            cwd=self.state.workspace,
            capture_output=True,
            text=True,
            timeout=120,
        )
        output = (result.stdout + result.stderr).strip()
        return output[:50000] if output else "(no output)"

    def todo_write(self, todos: list[dict[str, str]]) -> str:
        for index, todo in enumerate(todos):
            content = str(todo.get("content", "")).strip()
            status = str(todo.get("status", "pending")).strip()
            if not content:
                return f"Error: todos[{index}] missing content"
            if status not in ("pending", "in_progress", "completed"):
                return f"Error: todos[{index}] invalid status: {status}"
        self.todos = todos
        self.state.ensure()
        (self.state.tasks_dir / "todos.json").write_text(
            json.dumps(todos, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return f"Updated {len(todos)} todos"

    def load_skill(self, name: str) -> str:
        return self.skills.load(name)

    def memory_add(self, content: str, tags: list[str] | None = None) -> str:
        memory_id = self.memory.add(content, tags)
        return f"Added memory {memory_id}"

    def memory_search(self, query: str, limit: int = 5) -> str:
        records = self.memory.search(query, limit=limit)
        if not records:
            return "(no memories found)"
        return "\n".join(f"{item['id']}: {item['content']}" for item in records)

    def diff(self) -> str:
        result = subprocess.run(
            ["git", "diff", "--", "."],
            cwd=self.state.workspace,
            capture_output=True,
            text=True,
            timeout=30,
        )
        if result.returncode == 0:
            return result.stdout.strip() or "(no diff)"
        return (result.stdout + result.stderr).strip() or "Error: git diff failed"


def make_schema(properties: dict[str, Any], required: list[str] | None = None) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": required or []}


def build_tool_registry(
    state: HarnessState, skills: SkillRegistry, memory: MemoryStore
) -> ToolRegistry:
    workspace_tools = WorkspaceTools(state, skills, memory)
    registry = ToolRegistry()
    registry.register(
        Tool(
            "read_file",
            "Read a workspace file.",
            make_schema(
                {
                    "path": {"type": "string"},
                    "limit": {"type": "integer"},
                    "offset": {"type": "integer"},
                },
                ["path"],
            ),
            workspace_tools.read_file,
        )
    )
    registry.register(
        Tool(
            "write_file",
            "Write a workspace file.",
            make_schema({"path": {"type": "string"}, "content": {"type": "string"}}, ["path", "content"]),
            workspace_tools.write_file,
        )
    )
    registry.register(
        Tool(
            "edit_file",
            "Replace exact text in a workspace file once.",
            make_schema(
                {
                    "path": {"type": "string"},
                    "old_text": {"type": "string"},
                    "new_text": {"type": "string"},
                },
                ["path", "old_text", "new_text"],
            ),
            workspace_tools.edit_file,
        )
    )
    registry.register(
        Tool(
            "glob",
            "Find workspace files by glob pattern.",
            make_schema({"pattern": {"type": "string"}}, ["pattern"]),
            workspace_tools.glob,
        )
    )
    registry.register(
        Tool(
            "bash",
            "Run a shell command in the workspace.",
            make_schema({"command": {"type": "string"}}, ["command"]),
            workspace_tools.bash,
        )
    )
    registry.register(
        Tool(
            "todo_write",
            "Replace the current task checklist.",
            make_schema(
                {
                    "todos": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "properties": {
                                "content": {"type": "string"},
                                "status": {"type": "string"},
                            },
                            "required": ["content", "status"],
                        },
                    }
                },
                ["todos"],
            ),
            workspace_tools.todo_write,
        )
    )
    registry.register(
        Tool(
            "load_skill",
            "Load a skill by name.",
            make_schema({"name": {"type": "string"}}, ["name"]),
            workspace_tools.load_skill,
        )
    )
    registry.register(
        Tool(
            "memory_add",
            "Store a durable project memory.",
            make_schema(
                {
                    "content": {"type": "string"},
                    "tags": {"type": "array", "items": {"type": "string"}},
                },
                ["content"],
            ),
            workspace_tools.memory_add,
        )
    )
    registry.register(
        Tool(
            "memory_search",
            "Search project memories.",
            make_schema({"query": {"type": "string"}, "limit": {"type": "integer"}}, ["query"]),
            workspace_tools.memory_search,
        )
    )
    registry.register(
        Tool("diff", "Show current git diff.", make_schema({}), lambda: workspace_tools.diff())
    )
    return registry


def unified_diff(old: str, new: str, path: str) -> str:
    return "".join(
        difflib.unified_diff(
            old.splitlines(True),
            new.splitlines(True),
            fromfile=f"a/{path}",
            tofile=f"b/{path}",
        )
    )

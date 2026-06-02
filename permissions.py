from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from .state import HarnessState


ApprovalFn = Callable[[str, dict], bool]


DENY_LIST = ("rm -rf /", "shutdown", "reboot", "mkfs", "dd if=", ":(){")
DESTRUCTIVE_HINTS = ("rm ", "mv ", "chmod 777", "> /etc/", "git reset --hard")


@dataclass
class PermissionDecision:
    allowed: bool
    reason: str


class PermissionManager:
    def __init__(
        self,
        state: HarnessState,
        default: str = "ask_on_write_bash",
        approval_fn: ApprovalFn | None = None,
    ):
        self.state = state
        self.default = default
        self.approval_fn = approval_fn or self._prompt_approval

    def check(self, tool_name: str, tool_input: dict) -> PermissionDecision:
        if tool_name in ("read_file", "glob", "load_skill", "memory_search"):
            return self._record(tool_name, tool_input, True, "read-only tool")

        if tool_name == "bash":
            command = str(tool_input.get("command", ""))
            for pattern in DENY_LIST:
                if pattern in command:
                    return self._record(tool_name, tool_input, False, f"deny-list: {pattern}")
            if self.default == "trust_workspace" and not any(
                hint in command for hint in DESTRUCTIVE_HINTS
            ):
                return self._record(tool_name, tool_input, True, "trusted workspace")
            return self._ask(tool_name, tool_input, f"Run shell command: {command}")

        if tool_name in ("write_file", "edit_file", "todo_write", "memory_add"):
            if self.default == "read_only":
                return self._ask(tool_name, tool_input, f"Allow {tool_name}?")
            return self._ask(tool_name, tool_input, f"Allow {tool_name}?")

        if tool_name.startswith("mcp__"):
            return self._ask(tool_name, tool_input, f"Allow MCP tool {tool_name}?")

        return self._record(tool_name, tool_input, True, "tool allowed")

    def _ask(self, tool_name: str, tool_input: dict, prompt: str) -> PermissionDecision:
        allowed = self.approval_fn(prompt, {"tool": tool_name, "input": tool_input})
        return self._record(
            tool_name,
            tool_input,
            allowed,
            "approved by user" if allowed else "denied by user",
        )

    def _record(
        self, tool_name: str, tool_input: dict, allowed: bool, reason: str
    ) -> PermissionDecision:
        self.state.log_audit(
            {
                "tool": tool_name,
                "input": tool_input,
                "allowed": allowed,
                "reason": reason,
            }
        )
        return PermissionDecision(allowed=allowed, reason=reason)

    @staticmethod
    def _prompt_approval(prompt: str, context: dict) -> bool:
        print(f"\n[permission] {prompt}")
        choice = input("Allow? [y/N] ").strip().lower()
        return choice in ("y", "yes")

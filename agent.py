from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from .memory import MemoryStore
from .mcp import MCPRegistry
from .models import (
    ModelClient,
    block_id,
    block_input,
    block_name,
    block_type,
    build_default_client,
    extract_text,
    has_tool_use,
    serialize_content,
)
from .permissions import PermissionManager
from .skills import SkillRegistry
from .state import HarnessConfig, HarnessState
from .tools import ToolRegistry, build_tool_registry


SYSTEM_IDENTITY = (
    "You are Harness, a coding agent operating inside the user's workspace. "
    "Act directly with tools when useful. Keep final answers concise and grounded "
    "in what you inspected or changed."
)


@dataclass
class AgentRuntime:
    state: HarnessState
    config: HarnessConfig
    skills: SkillRegistry
    memory: MemoryStore
    tools: ToolRegistry
    permissions: PermissionManager
    mcp: MCPRegistry
    client: ModelClient


class HarnessAgent:
    def __init__(self, runtime: AgentRuntime, session_id: str | None = None):
        self.runtime = runtime
        self.session_id = session_id or runtime.state.new_session_id()
        self.messages = (
            runtime.state.load_messages(self.session_id) if session_id else []
        )

    def run_user_turn(self, prompt: str) -> str:
        user_message = {"role": "user", "content": prompt}
        self._append_message(user_message)
        final_text = ""
        for _ in range(60):
            response = self.runtime.client.create(
                model=self.runtime.config.model,
                system=self.assemble_system_prompt(prompt),
                messages=self.messages,
                tools=self.runtime.tools.specs(),
                max_tokens=self.runtime.config.max_tokens,
            )
            assistant_message = {
                "role": "assistant",
                "content": serialize_content(response.content),
            }
            self._append_message(assistant_message)
            final_text = extract_text(response.content)
            if not has_tool_use(response.content):
                return final_text

            tool_results = []
            for block in response.content:
                if block_type(block) != "tool_use":
                    continue
                name = block_name(block)
                args = block_input(block)
                decision = self.runtime.permissions.check(name, args)
                if decision.allowed:
                    output = self.runtime.tools.call(name, args)
                else:
                    output = f"Permission denied: {decision.reason}"
                tool_results.append(
                    {
                        "type": "tool_result",
                        "tool_use_id": block_id(block),
                        "content": output,
                    }
                )
                self.runtime.state.append_session_event(
                    self.session_id,
                    {
                        "event": "tool",
                        "tool": name,
                        "input": args,
                        "allowed": decision.allowed,
                        "output": output[:2000],
                    },
                )
            self._append_message({"role": "user", "content": tool_results})
        return final_text or "Stopped after reaching the tool loop limit."

    def assemble_system_prompt(self, query: str = "") -> str:
        memories = self.runtime.memory.render_relevant(query)
        sections = [
            SYSTEM_IDENTITY,
            f"Workspace: {self.runtime.state.workspace}",
            f"Model provider: {self.runtime.config.provider}. Model: {self.runtime.config.model}.",
            "Available skills:\n" + self.runtime.skills.catalog(),
            "Use load_skill(name) before applying specialized local guidance.",
            "Permission model: reads are allowed; writes, bash, memory writes, and MCP tools may require approval.",
        ]
        if memories:
            sections.append("Relevant memories:\n" + memories)
        return "\n\n".join(sections)

    def _append_message(self, message: dict[str, Any]) -> None:
        self.messages.append(message)
        self.runtime.state.append_session_event(
            self.session_id, {"event": "message", "message": message}
        )


def build_runtime(
    workspace: Path | None = None,
    model: str | None = None,
    client: ModelClient | None = None,
    approval_fn=None,
) -> AgentRuntime:
    state = HarnessState(workspace)
    state.ensure()
    config = state.load_config(model_override=model)
    skills = SkillRegistry([state.workspace / "skills", state.skills_dir])
    skills.scan()
    memory = MemoryStore(state.memory_dir)
    tools = build_tool_registry(state, skills, memory)
    permissions = PermissionManager(
        state,
        default=config.permission_default,
        approval_fn=approval_fn,
    )
    mcp = MCPRegistry(config.raw)
    return AgentRuntime(
        state=state,
        config=config,
        skills=skills,
        memory=memory,
        tools=tools,
        permissions=permissions,
        mcp=mcp,
        client=client or build_default_client(),
    )

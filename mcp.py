from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass
class MCPServer:
    name: str
    command: str
    args: list[str]


class MCPRegistry:
    def __init__(self, config: dict[str, Any] | None = None):
        self.config = config or {}

    def list_servers(self) -> list[MCPServer]:
        raw = self.config.get("mcp", {})
        servers = raw.get("servers", {}) if isinstance(raw, dict) else {}
        result = []
        for name, value in servers.items():
            if not isinstance(value, dict):
                continue
            command = str(value.get("command", ""))
            args = value.get("args", [])
            if not isinstance(args, list):
                args = []
            result.append(MCPServer(name=str(name), command=command, args=[str(a) for a in args]))
        return result

    def render_status(self) -> str:
        servers = self.list_servers()
        if not servers:
            return "(no MCP servers configured)"
        return "\n".join(
            f"{server.name}: {server.command} {' '.join(server.args)}".strip()
            for server in servers
        )

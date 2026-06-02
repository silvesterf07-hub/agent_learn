from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .agent import HarnessAgent, build_runtime


HELP_TEXT = """Commands:
  /help                 Show this help
  /exit                 Exit the session
  /sessions             List saved sessions
  /resume <id>          Print a hint to resume a session
  /model [id]           Show or switch model for this process
  /permissions          Show current permission policy
  /skills               List available skills
  /memory add <text>    Add project memory
  /memory list          List project memories
  /memory search <q>    Search project memories
  /todo                 Show persisted todo file if present
  /diff                 Show current git diff
  /mcp list             Show configured MCP placeholder status
  /compact              Mark compaction as requested (automatic compaction is vNext)
"""


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="harness",
        description="Project-local coding agent CLI.",
    )
    parser.add_argument("prompt", nargs="*", help="Optional one-shot prompt.")
    parser.add_argument("--resume", help="Resume a session id.")
    parser.add_argument("--model", help="Override MODEL_ID for this run.")
    parser.add_argument("--cwd", help="Workspace directory. Defaults to cwd.")
    parser.add_argument("--version", action="store_true", help="Print version and exit.")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.version:
        print(__version__)
        return 0

    workspace = Path(args.cwd).resolve() if args.cwd else Path.cwd()
    try:
        runtime = build_runtime(workspace=workspace, model=args.model)
    except Exception as exc:
        print(f"Failed to initialize Harness: {exc}", file=sys.stderr)
        print(
            "Check ANTHROPIC_API_KEY, MODEL_ID, and optional ANTHROPIC_BASE_URL.",
            file=sys.stderr,
        )
        return 2
    agent = HarnessAgent(runtime, session_id=args.resume)

    if args.prompt:
        prompt = " ".join(args.prompt)
        print(agent.run_user_turn(prompt))
        print(f"\n[session] {agent.session_id}")
        return 0

    return repl(agent)


def repl(agent: HarnessAgent) -> int:
    print(f"Harness {__version__}  session={agent.session_id}")
    print("Type /help for commands, /exit to quit.")
    while True:
        try:
            query = input("harness >> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if not query:
            continue
        if query.startswith("/"):
            should_exit = handle_command(agent, query)
            if should_exit:
                return 0
            continue
        print(agent.run_user_turn(query))


def handle_command(agent: HarnessAgent, command: str) -> bool:
    runtime = agent.runtime
    if command in ("/exit", "/quit"):
        return True
    if command == "/help":
        print(HELP_TEXT)
        return False
    if command == "/sessions":
        sessions = runtime.state.list_sessions()
        print("\n".join(sessions) if sessions else "(no sessions)")
        return False
    if command.startswith("/resume"):
        parts = command.split(maxsplit=1)
        if len(parts) == 1:
            print("Usage: /resume <session-id>")
        else:
            print(f"Run: harness --resume {parts[1]}")
        return False
    if command.startswith("/model"):
        parts = command.split(maxsplit=1)
        if len(parts) == 1:
            print(runtime.config.model)
        else:
            runtime.config.model = parts[1].strip()
            print(f"model={runtime.config.model}")
        return False
    if command == "/permissions":
        print(runtime.config.permission_default)
        return False
    if command == "/skills":
        print(runtime.skills.catalog())
        return False
    if command.startswith("/memory"):
        handle_memory(runtime, command)
        return False
    if command == "/todo":
        path = runtime.state.tasks_dir / "todos.json"
        print(path.read_text(encoding="utf-8") if path.exists() else "(no todos)")
        return False
    if command == "/diff":
        print(runtime.tools.call("diff", {}))
        return False
    if command.startswith("/mcp"):
        print(runtime.mcp.render_status())
        print("Live MCP stdio transport is vNext; this release defines config and CLI surface.")
        return False
    if command == "/compact":
        runtime.state.append_session_event(
            agent.session_id, {"event": "compact_requested"}
        )
        print("Compaction requested. Automatic summarization is vNext.")
        return False
    print(f"Unknown command: {command}")
    return False


def handle_memory(runtime, command: str) -> None:
    parts = command.split(maxsplit=2)
    if len(parts) == 1:
        print("Usage: /memory add|list|search ...")
        return
    action = parts[1]
    value = parts[2] if len(parts) > 2 else ""
    if action == "add":
        if not value:
            print("Usage: /memory add <text>")
            return
        print(runtime.memory.add(value))
    elif action == "list":
        records = runtime.memory.list()
        print("\n".join(f"{item['id']}: {item['content']}" for item in records) or "(no memories)")
    elif action == "search":
        records = runtime.memory.search(value)
        print("\n".join(f"{item['id']}: {item['content']}" for item in records) or "(no memories)")
    else:
        print("Usage: /memory add|list|search ...")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

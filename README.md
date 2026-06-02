# Harness Agent

Harness Agent is a project-local coding agent CLI distilled from the lessons in
this repository. The tutorial chapters remain unchanged; this package is the
usable tool surface.

## Install

From the repository root:

```bash
pip install -e .
```

Set credentials in `.env` or the shell:

```bash
ANTHROPIC_API_KEY=sk-ant-...
MODEL_ID=claude-sonnet-4-6
```

Anthropic-compatible providers can also set `ANTHROPIC_BASE_URL`.

For a local llama.cpp server, use its OpenAI-compatible endpoint:

```bash
MODEL_PROVIDER=openai
OPENAI_BASE_URL=http://127.0.0.1:11434/v1
OPENAI_API_KEY=local
MODEL_ID=<your-loaded-model-name>
```

Do not use `ANTHROPIC_BASE_URL` for llama.cpp unless your server explicitly
implements Anthropic's `/v1/messages` API. llama.cpp normally serves
OpenAI-compatible `/v1/chat/completions`.

## Run

```bash
harness
harness "read the README and summarize the project"
harness --resume <session-id>
```

Runtime state is stored under `.harness/` in the current workspace.

## REPL Commands

- `/help` shows commands.
- `/sessions` lists saved sessions.
- `/model [id]` shows or changes the model for the current process.
- `/skills` lists available `SKILL.md` files.
- `/memory add|list|search` manages project memory.
- `/todo` shows the persisted checklist.
- `/diff` shows the current git diff.
- `/mcp list` shows configured MCP servers.

## Current Scope

The first implementation focuses on a stable single-agent coding workflow:
file tools, bash, permissions, sessions, skills, memory, diff inspection, and
an MCP configuration surface. Multi-agent execution, worktrees, background
tasks, automatic compaction, and live MCP stdio transport are intentionally
left as the next implementation layer.

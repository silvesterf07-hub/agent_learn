from __future__ import annotations

import os
import json
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class TextBlock:
    text: str
    type: str = "text"


@dataclass
class ToolUseBlock:
    id: str
    name: str
    input: dict[str, Any]
    type: str = "tool_use"


@dataclass
class ModelResponse:
    content: list[Any]
    stop_reason: str | None = None


class ModelClient(Protocol):
    def create(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int,
    ) -> ModelResponse:
        ...


class AnthropicModelClient:
    def __init__(self, base_url: str | None = None):
        try:
            from anthropic import Anthropic
        except ImportError as exc:
            raise RuntimeError(
                "anthropic is not installed. Install this package with its dependencies."
            ) from exc
        self._client = Anthropic(base_url=base_url)

    def create(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int,
    ):
        return self._client.messages.create(
            model=model,
            system=system,
            messages=messages,
            tools=tools,
            max_tokens=max_tokens,
        )


class OpenAICompatibleModelClient:
    def __init__(self, base_url: str, api_key: str | None = None):
        self.base_url = normalize_openai_base_url(base_url)
        self.api_key = api_key or "local"

    def create(
        self,
        *,
        model: str,
        system: str,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int,
    ) -> ModelResponse:
        payload = {
            "model": model,
            "messages": to_openai_messages(system, messages),
            "tools": to_openai_tools(tools),
            "tool_choice": "auto",
            "max_tokens": max_tokens,
        }
        data = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/chat/completions",
            data=data,
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self.api_key}",
            },
            method="POST",
        )
        try:
            with urllib.request.urlopen(request, timeout=600) as response:
                raw = json.loads(response.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            raise RuntimeError(f"OpenAI-compatible API error {exc.code}: {body}") from exc
        choice = raw.get("choices", [{}])[0]
        message = choice.get("message", {}) or {}
        content: list[Any] = []
        if message.get("content"):
            content.append(TextBlock(str(message["content"])))
        for tool_call in message.get("tool_calls") or []:
            function = tool_call.get("function", {}) or {}
            arguments = function.get("arguments") or "{}"
            try:
                parsed_args = json.loads(arguments)
            except json.JSONDecodeError:
                parsed_args = {"_raw_arguments": arguments}
            content.append(
                ToolUseBlock(
                    id=str(tool_call.get("id", "")),
                    name=str(function.get("name", "")),
                    input=parsed_args if isinstance(parsed_args, dict) else {},
                )
            )
        return ModelResponse(
            content=content or [TextBlock("")],
            stop_reason="tool_use" if any(block_type(b) == "tool_use" for b in content) else choice.get("finish_reason"),
        )


def build_default_client() -> ModelClient:
    provider = os.getenv("MODEL_PROVIDER", "").lower().strip()
    if provider in ("openai", "llama.cpp", "llamacpp") or os.getenv("OPENAI_BASE_URL") or os.getenv("LLAMA_CPP_BASE_URL"):
        base_url = (
            os.getenv("OPENAI_BASE_URL")
            or os.getenv("LLAMA_CPP_BASE_URL")
            or "http://127.0.0.1:11434/v1"
        )
        return OpenAICompatibleModelClient(
            base_url=base_url,
            api_key=os.getenv("OPENAI_API_KEY") or os.getenv("LLAMA_CPP_API_KEY") or "local",
        )
    if os.getenv("ANTHROPIC_BASE_URL"):
        os.environ.pop("ANTHROPIC_AUTH_TOKEN", None)
    return AnthropicModelClient(base_url=os.getenv("ANTHROPIC_BASE_URL"))


def normalize_openai_base_url(base_url: str) -> str:
    base = base_url.rstrip("/")
    if base.endswith("/v1"):
        return base
    return f"{base}/v1"


def to_openai_tools(tools: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": tool["name"],
                "description": tool.get("description", ""),
                "parameters": tool.get("input_schema", {"type": "object", "properties": {}}),
            },
        }
        for tool in tools
    ]


def to_openai_messages(system: str, messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = [{"role": "system", "content": system}]
    for message in messages:
        role = message.get("role", "user")
        content = message.get("content", "")
        if isinstance(content, str):
            converted.append({"role": role, "content": content})
            continue
        if isinstance(content, list) and all(
            isinstance(item, dict) and item.get("type") == "tool_result"
            for item in content
        ):
            for item in content:
                converted.append(
                    {
                        "role": "tool",
                        "tool_call_id": item.get("tool_use_id", ""),
                        "content": str(item.get("content", "")),
                    }
                )
            continue
        if role == "assistant" and isinstance(content, list):
            text_parts = []
            tool_calls = []
            for item in content:
                if not isinstance(item, dict):
                    continue
                if item.get("type") == "text":
                    text_parts.append(str(item.get("text", "")))
                elif item.get("type") == "tool_use":
                    tool_calls.append(
                        {
                            "id": item.get("id", ""),
                            "type": "function",
                            "function": {
                                "name": item.get("name", ""),
                                "arguments": json.dumps(item.get("input", {}), ensure_ascii=False),
                            },
                        }
                    )
            msg: dict[str, Any] = {
                "role": "assistant",
                "content": "\n".join(part for part in text_parts if part) or None,
            }
            if tool_calls:
                msg["tool_calls"] = tool_calls
            converted.append(msg)
            continue
        converted.append({"role": role, "content": str(content)})
    return converted


def extract_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return str(content)
    parts = []
    for block in content:
        text = getattr(block, "text", None)
        if text is not None:
            parts.append(str(text))
        elif isinstance(block, dict) and block.get("type") == "text":
            parts.append(str(block.get("text", "")))
    return "\n".join(part for part in parts if part).strip()


def has_tool_use(content: Any) -> bool:
    if not isinstance(content, list):
        return False
    for block in content:
        if getattr(block, "type", None) == "tool_use":
            return True
        if isinstance(block, dict) and block.get("type") == "tool_use":
            return True
    return False


def block_type(block: Any) -> str | None:
    if isinstance(block, dict):
        return block.get("type")
    return getattr(block, "type", None)


def block_name(block: Any) -> str:
    if isinstance(block, dict):
        return str(block.get("name", ""))
    return str(getattr(block, "name", ""))


def block_id(block: Any) -> str:
    if isinstance(block, dict):
        return str(block.get("id", ""))
    return str(getattr(block, "id", ""))


def block_input(block: Any) -> dict[str, Any]:
    if isinstance(block, dict):
        value = block.get("input", {})
    else:
        value = getattr(block, "input", {})
    return value if isinstance(value, dict) else {}


def serialize_content(content: Any) -> Any:
    if isinstance(content, str):
        return content
    if not isinstance(content, list):
        return str(content)
    return [serialize_block(block) for block in content]


def serialize_block(block: Any) -> dict[str, Any]:
    if isinstance(block, dict):
        return block
    kind = getattr(block, "type", None)
    if kind == "text":
        return {"type": "text", "text": getattr(block, "text", "")}
    if kind == "tool_use":
        return {
            "type": "tool_use",
            "id": getattr(block, "id", ""),
            "name": getattr(block, "name", ""),
            "input": getattr(block, "input", {}) or {},
        }
    return {"type": str(kind or "unknown"), "text": str(block)}

"""The DM's model client: a small seam so the bot can run on a scripted fake, offline, or against Claude.

`anthropic` is imported only when an AnthropicClient is made, so the rules core and the tests never need it."""
from __future__ import annotations

import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Protocol

OFFLINE_TEXT = "🎲 The DM is not connected yet (no API key)."
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Models that take server-side refusal fallbacks (fallbacks: "default"); others get none.
FALLBACK_MODELS = frozenset({"claude-sonnet-5-5", "claude-opus-5-5", "claude-fable-5-2"})


class DMClientError(RuntimeError):
    """The model could not be reached (network, server errors after the SDK's own retries)."""


@dataclass(frozen=True)
class Usage:
    input_tokens: int
    output_tokens: int
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0

    @property
    def total(self) -> int:
        return self.input_tokens + self.output_tokens + self.cache_write_tokens + self.cache_read_tokens


@dataclass
class DMRequest:
    model: str
    max_tokens: int
    effort: str
    tools: list[dict]
    system: list[dict]
    messages: list[dict]
    output_schema: dict | None = None    # a strict JSON schema: the reply is JSON (helper calls)


@dataclass(frozen=True)
class DMResult:
    content: list[dict]          # the assistant's blocks, kept whole to send back in a tool loop
    stop_reason: str
    usage: Usage
    model: str

    @property
    def text(self) -> str:
        return "\n\n".join(b["text"] for b in self.content if b.get("type") == "text" and b.get("text")).strip()

    def json(self):
        """The reply as JSON, for structured-output calls."""
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as e:
            raise DMClientError(f"The reply was not valid JSON: {e}") from e

    @property
    def tool_calls(self) -> list[dict]:
        return [b for b in self.content if b.get("type") == "tool_use"]


class DMClient(Protocol):
    def respond(self, request: DMRequest) -> DMResult: ...


def text_result(text: str, usage: Usage | None = None, *, stop_reason: str = "end_turn",
                model: str = "claude-sonnet-5-5") -> DMResult:
    return DMResult([{"type": "text", "text": text}], stop_reason, usage or Usage(0, 0), model)


def json_result(obj, usage: Usage | None = None, *, model: str = "claude-haiku-5-5") -> DMResult:
    return text_result(json.dumps(obj), usage, model=model)


def tool_result(text: str, *calls: tuple[str, dict], usage: Usage | None = None,
                model: str = "claude-sonnet-5-5") -> DMResult:
    """A scripted reply that calls tools: each call is (tool_use id, input), a request_check, or (tool_use id, input,
    tool name)."""
    content = [{"type": "text", "text": text}] if text else []
    content += [{"type": "tool_use", "id": c[0], "name": c[2] if len(c) > 2 else "request_check", "input": dict(c[1])}
                for c in calls]
    return DMResult(content, "tool_use", usage or Usage(0, 0), model)


@dataclass
class ScriptedClient:
    """Plays back scripted results in order and keeps every request, for tests and dry runs."""
    script: Iterable[DMResult]
    requests: list[DMRequest] = field(default_factory=list)

    def __post_init__(self) -> None:
        self._left = list(self.script)

    def respond(self, request: DMRequest) -> DMResult:
        self.requests.append(request)
        if not self._left:
            raise AssertionError("The DM was asked for more calls than scripted.")
        return self._left.pop(0)


class OfflineClient:
    """Used when there is no API key: every turn says so and spends nothing."""
    offline = True

    def respond(self, request: DMRequest) -> DMResult:
        return text_result(OFFLINE_TEXT, Usage(0, 0), model="offline")


class AnthropicClient:
    """Claude through the official SDK. The key comes from settings (the environment, .env or, in AWS, SSM)."""

    def __init__(self, api_key: str, sdk=None) -> None:
        if sdk is None:
            import anthropic  # lazy: only the bot with a key needs it
            sdk = anthropic.Anthropic(api_key=api_key)
        self._sdk = sdk

    def __repr__(self) -> str:
        return "AnthropicClient()"

    def respond(self, request: DMRequest) -> DMResult:
        output_config: dict = {"effort": request.effort}
        if request.output_schema is not None:
            output_config["format"] = {"type": "json_schema", "schema": request.output_schema}
        kw = {"model": request.model, "max_tokens": request.max_tokens, "system": request.system,
              "messages": request.messages, "output_config": output_config}
        if request.tools:
            kw["tools"] = request.tools
        if request.model in FALLBACK_MODELS:
            kw |= {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        try:
            response = self._sdk.beta.messages.create(**kw)
        except Exception as e:
            if _is_api_error(e):
                raise DMClientError(f"{type(e).__name__}: {e}") from e
            raise
        u = response.usage
        usage = Usage(u.input_tokens or 0, u.output_tokens or 0, getattr(u, "cache_creation_input_tokens", 0) or 0,
                      getattr(u, "cache_read_input_tokens", 0) or 0)
        content = [b.to_dict() for b in response.content]
        return DMResult(content, response.stop_reason or "end_turn", usage, response.model or request.model)


def _is_api_error(e: Exception) -> bool:
    try:
        import anthropic
    except ImportError:
        return False
    return isinstance(e, anthropic.APIError)

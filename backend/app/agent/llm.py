"""The only module that talks to the AI provider (Groq, D-062).

Groq's API has the widely used "chat completions" format: JSON over HTTPS,
answers streamed as Server-Sent Events. We call it with the HTTP client the
project already has.

Manual tool calling: the model gets tool DEFINITIONS and can only ask for a
call. The orchestrator decides whether it runs.

The API key stays in this process. There is no mock mode: without a key the
agent endpoints answer 503. Tests replace the ``Llm`` object instead.
"""

import asyncio
import json
import logging
import math
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from typing import Any, Protocol

import httpx2

from app.core.config import Settings
from app.core.errors import AppError

logger = logging.getLogger(__name__)

GROQ_URL = "https://api.groq.com/openai/v1"
# Also counted by Groq against the tokens-per-minute limit, so keep it modest.
MAX_OUTPUT_TOKENS = 700
# The free plan allows few tokens per minute. When Groq says "try again in N
# seconds", waiting is better for the user than an error, up to this limit.
MAX_WAITS = 2
MAX_WAIT_SECONDS = 60.0

# One message: {"role": "user" | "assistant" | "tool", "content": ..., ...}
Message = dict[str, Any]


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True)
class ToolCall:
    """What the model ASKS for. Unchecked."""

    id: str
    name: str
    arguments: dict[str, Any]


@dataclass(frozen=True)
class Chunk:
    """A piece of the answer. The model's reasoning has no field here."""

    text: str = ""
    calls: list[ToolCall] = field(default_factory=list)
    finish: str | None = None  # stop | tool_calls | length | invalid_call
    input_tokens: int = 0
    output_tokens: int = 0


class LlmError(Exception):
    """A model failure, reduced to a code. Never carries the provider's text."""

    def __init__(self, code: str, wait_seconds: float | None = None) -> None:
        super().__init__(code)
        self.code = code  # llm_rate_limited | llm_timeout | llm_unavailable
        self.wait_seconds = wait_seconds  # llm_rate_limited: when it makes sense to try again


class _RateLimitedError(Exception):
    def __init__(self, wait_seconds: float) -> None:
        self.wait_seconds = wait_seconds


class AgentNotConfiguredError(AppError):
    status_code = 503
    code = "agent_not_configured"

    def __init__(self) -> None:
        super().__init__("The ordering assistant is not configured on this server.")


class Llm(Protocol):
    def stream(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolDefinition],
        allow_tools: bool,
    ) -> AsyncIterator[Chunk]: ...


class GroqLlm:
    def __init__(self, settings: Settings, http_client: httpx2.AsyncClient | None = None) -> None:
        self._model = settings.groq_model
        self._headers = {"Authorization": f"Bearer {settings.groq_api_key.get_secret_value()}"}
        self._http = http_client or httpx2.AsyncClient(timeout=settings.agent_llm_timeout_seconds)

    async def stream(
        self,
        *,
        system: str,
        messages: list[Message],
        tools: list[ToolDefinition],
        allow_tools: bool,
    ) -> AsyncIterator[Chunk]:
        body = {
            "model": self._model,
            "messages": [{"role": "system", "content": system}, *messages],
            "tools": [
                {
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                }
                for t in tools
            ],
            "tool_choice": "auto" if allow_tools else "none",
            "max_completion_tokens": MAX_OUTPUT_TOKENS,
            "temperature": 0.2,  # ordering needs steady answers, not creative ones
            "stream": True,
            "stream_options": {"include_usage": True},
        }
        if self._model.startswith("qwen/"):
            body["reasoning_effort"] = "none"  # saves tokens; reasoning is never shown anyway
        elif self._model.startswith("openai/gpt-oss"):
            body["reasoning_effort"] = "low"  # these models cannot switch it off
        for attempt in range(MAX_WAITS + 1):
            emitted = False
            try:
                async for chunk in self._request(body):
                    emitted = True
                    yield chunk
                return
            except _RateLimitedError as limit:
                logger.warning("Groq rate limit", extra={"wait_seconds": limit.wait_seconds})
                if attempt == MAX_WAITS or limit.wait_seconds > MAX_WAIT_SECONDS:
                    raise LlmError("llm_rate_limited", limit.wait_seconds) from None
                await asyncio.sleep(limit.wait_seconds)
            except httpx2.TimeoutException:
                # Once output has escaped to the caller, replaying the stream
                # could duplicate text or tool requests. Never retry then.
                if emitted or attempt == MAX_WAITS:
                    raise LlmError("llm_timeout") from None
                await asyncio.sleep(float(2**attempt))
            except httpx2.HTTPError as exc:
                logger.warning("Groq connection failed", extra={"error_type": type(exc).__name__})
                raise LlmError("llm_unavailable") from None

    async def _request(self, body: dict[str, Any]) -> AsyncIterator[Chunk]:
        async with self._http.stream(
            "POST", f"{GROQ_URL}/chat/completions", json=body, headers=self._headers
        ) as response:
            if response.status_code == 429:
                raise _RateLimitedError(_seconds(response.headers.get("retry-after")))
            if response.is_error:
                await response.aread()
                yield _failure(response.status_code, _json(response.text).get("error"))
                return
            calls: dict[int, dict[str, str]] = {}
            usage: dict[str, Any] = {}
            completed = False
            finished = False
            async for line in response.aiter_lines():
                if not line.startswith("data:"):
                    continue
                raw = line.removeprefix("data:").strip()
                if raw == "[DONE]":
                    completed = True
                    break
                data = _json(raw)
                if not data:
                    raise LlmError("llm_unavailable")
                if data.get("error"):
                    yield _failure(response.status_code, data["error"])
                    return
                usage = data.get("usage") or usage  # may be sent twice: keep one
                for choice in data.get("choices") or []:
                    delta = choice.get("delta") or {}
                    # delta["reasoning"], if any, is dropped here on purpose.
                    if delta.get("content"):
                        yield Chunk(text=delta["content"])
                    _collect(calls, delta.get("tool_calls") or [])
                    if choice.get("finish_reason"):
                        finished = True
                        yield Chunk(finish=choice["finish_reason"])
            if not completed or not finished:
                raise LlmError("llm_unavailable")
            yield Chunk(
                input_tokens=usage.get("prompt_tokens") or 0,
                output_tokens=usage.get("completion_tokens") or 0,
            )
            if calls:
                yield Chunk(calls=[_tool_call(calls[i], i) for i in sorted(calls)])

    async def aclose(self) -> None:
        await self._http.aclose()


def _collect(calls: dict[int, dict[str, str]], deltas: list[dict[str, Any]]) -> None:
    """A tool call may arrive in pieces; put them together by index."""
    for delta in deltas:
        call = calls.setdefault(delta.get("index") or 0, {"id": "", "name": "", "arguments": ""})
        function = delta.get("function") or {}
        call["id"] = delta.get("id") or call["id"]
        call["name"] = function.get("name") or call["name"]
        call["arguments"] += function.get("arguments") or ""


def _tool_call(raw: dict[str, str], index: int) -> ToolCall:
    try:
        arguments = json.loads(raw["arguments"] or "{}")
        if arguments is None:
            arguments = {}
    except ValueError:
        arguments = None
    if not isinstance(arguments, dict):
        # Our strict validation refuses this and tells the model why.
        arguments = {"arguments_were_not_a_json_object": True}
    return ToolCall(raw["id"] or f"call_{index}", raw["name"], arguments)


def _failure(status: int, error: Any) -> Chunk:
    """The code and status only are logged: the message may quote the request."""
    code = error.get("code") if isinstance(error, dict) else None
    logger.warning("Groq request failed", extra={"http_code": status, "error_code": code})
    if code == "tool_use_failed":
        return Chunk(finish="invalid_call")  # a garbled tool call: worth asking again
    raise LlmError("llm_rate_limited" if code == "rate_limit_exceeded" else "llm_unavailable")


def _json(text: str) -> dict[str, Any]:
    try:
        data = json.loads(text)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


def _seconds(value: str | None) -> float:
    try:
        seconds = float(value or 10)
        return max(1.0, seconds) if math.isfinite(seconds) else 10.0
    except ValueError:
        try:
            date = parsedate_to_datetime(value or "")
            if date.tzinfo is None:
                date = date.replace(tzinfo=UTC)
            return max(1.0, (date - datetime.now(UTC)).total_seconds())
        except (ValueError, TypeError, OverflowError):
            return 10.0


def build_llm(settings: Settings) -> GroqLlm | None:
    """None when no key is configured (the endpoints then say 503)."""
    if not settings.groq_api_key.get_secret_value() or not settings.groq_model:
        return None
    return GroqLlm(settings)

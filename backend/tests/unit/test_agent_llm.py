"""The Groq adapter, with only the network faked."""

import asyncio
import json
from collections.abc import Callable
from typing import Any

import httpx2
import pytest

from app.agent import llm as llm_module
from app.agent.llm import Chunk, GroqLlm, LlmError, ToolCall, ToolDefinition, build_llm
from app.core.config import Settings

KEY = "test-key-that-must-not-leak"
Handler = Callable[[httpx2.Request], httpx2.Response]


@pytest.fixture
def settings(make_settings: Callable[..., Settings]) -> Settings:
    return make_settings(groq_api_key=KEY, groq_model="qwen/test")


@pytest.fixture
def waits(monkeypatch: pytest.MonkeyPatch) -> list[float]:
    """Record the waits instead of waiting."""
    seen: list[float] = []

    async def sleep(seconds: float) -> None:
        seen.append(seconds)

    monkeypatch.setattr(llm_module.asyncio, "sleep", sleep)
    return seen


def _run(settings: Settings, handler: Handler, allow_tools: bool = True) -> list[Chunk]:
    async def go() -> list[Chunk]:
        async with httpx2.AsyncClient(transport=httpx2.MockTransport(handler)) as http:
            stream = GroqLlm(settings, http).stream(
                system="Be kind.",
                messages=[{"role": "user", "content": "hi"}],
                tools=[ToolDefinition("view_cart", "Show it", {"type": "object"})],
                allow_tools=allow_tools,
            )
            return [chunk async for chunk in stream]

    return asyncio.run(go())


def _sse(*events: dict[str, Any]) -> httpx2.Response:
    body = "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"
    return httpx2.Response(200, text=body, headers={"content-type": "text/event-stream"})


def _delta(finish: str | None = None, **delta: Any) -> dict[str, Any]:
    return {"choices": [{"index": 0, "delta": delta, "finish_reason": finish}]}


def _call(arguments: str, **rest: Any) -> dict[str, Any]:
    return {"index": 0, "function": {"arguments": arguments, **rest}}


def test_request_and_streamed_reply(settings: Settings) -> None:
    seen: list[httpx2.Request] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        seen.append(request)
        return _sse(
            _delta(role="assistant", reasoning="SECRET REASONING"),
            _delta(content="One "),
            _delta(content="moment"),
            _delta(tool_calls=[{**_call('{"quan', name="view_cart"), "id": "c1"}]),
            _delta(tool_calls=[_call('tity": 2}')]),
            {**_delta("tool_calls"), "usage": {"prompt_tokens": 7, "completion_tokens": 3}},
            {"choices": [], "usage": {"prompt_tokens": 7, "completion_tokens": 3}},
        )

    chunks = _run(settings, handler)
    [request] = seen
    assert str(request.url) == "https://api.groq.com/openai/v1/chat/completions"
    assert request.headers["authorization"] == f"Bearer {KEY}"
    body = json.loads(request.content)
    assert body["model"] == "qwen/test"
    assert body["messages"][0] == {"role": "system", "content": "Be kind."}
    assert body["tools"][0]["function"]["name"] == "view_cart"
    assert body["tool_choice"] == "auto"

    assert "".join(c.text for c in chunks) == "One moment"
    assert "SECRET" not in str(chunks)
    assert [c for chunk in chunks for c in chunk.calls] == [
        ToolCall("c1", "view_cart", {"quantity": 2})
    ]
    assert sum(c.input_tokens for c in chunks) == 7


def test_the_last_step_forbids_tools(settings: Settings) -> None:
    choices = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        choices.append(json.loads(request.content)["tool_choice"])
        return _sse(_delta("stop", content="x"))

    _run(settings, handler, allow_tools=False)
    assert choices == ["none"]


@pytest.mark.parametrize("arguments", ["{broken", "[1]", '"text"'])
def test_arguments_that_are_not_an_object_are_marked(settings: Settings, arguments: str) -> None:
    reply = _sse(_delta("tool_calls", tool_calls=[_call(arguments, name="view_cart")]))
    [call] = [c for chunk in _run(settings, lambda _r: reply) for c in chunk.calls]
    assert call.arguments == {"arguments_were_not_a_json_object": True}


def test_a_garbled_tool_call_can_be_asked_again(settings: Settings) -> None:
    error = {"error": {"code": "tool_use_failed", "message": "x"}}
    for reply in (httpx2.Response(400, json=error), _sse(error)):
        assert _run(settings, lambda _r, reply=reply: reply)[-1].finish == "invalid_call"


def test_a_short_rate_limit_is_waited_out(settings: Settings, waits: list[float]) -> None:
    replies = [
        httpx2.Response(429, headers={"retry-after": "7"}, json={}),
        _sse(_delta("stop", content="Hi")),
    ]
    chunks = _run(settings, lambda _r: replies.pop(0))
    assert (waits, chunks[0].text) == ([7.0], "Hi")


@pytest.mark.parametrize(("retry_after", "expected"), [("5", [5.0, 5.0]), ("3000", [])])
def test_a_long_rate_limit_is_an_error(
    settings: Settings, waits: list[float], retry_after: str, expected: list[float]
) -> None:
    reply = {"headers": {"retry-after": retry_after}, "json": {}}
    with pytest.raises(LlmError) as caught:
        _run(settings, lambda _r: httpx2.Response(429, **reply))
    assert (caught.value.code, waits) == ("llm_rate_limited", expected)
    assert caught.value.wait_seconds == float(retry_after)


@pytest.mark.parametrize("status", [401, 403, 413, 500, 503])
def test_provider_errors_become_codes_without_their_text(
    settings: Settings, caplog: pytest.LogCaptureFixture, status: int
) -> None:
    error = {"error": {"code": "invalid_api_key", "message": f"bad key {KEY}"}}
    with pytest.raises(LlmError) as caught:
        _run(settings, lambda _r: httpx2.Response(status, json=error))
    assert caught.value.code == "llm_unavailable"
    assert KEY not in caplog.text + str(caught.value)


def test_timeouts_and_broken_connections(settings: Settings) -> None:
    def slow(_request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ReadTimeout("slow")

    def broken(_request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("no route")

    for handler, code in ((slow, "llm_timeout"), (broken, "llm_unavailable")):
        with pytest.raises(LlmError) as caught:
            _run(settings, handler)
        assert caught.value.code == code


def test_timeout_before_output_is_retried_with_backoff(
    settings: Settings, waits: list[float]
) -> None:
    attempts = 0

    def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise httpx2.ReadTimeout("slow")
        return _sse(_delta("stop", content="Hello"))

    assert any(chunk.text == "Hello" for chunk in _run(settings, handler))
    assert attempts == 3
    assert waits == [1.0, 2.0]


@pytest.mark.parametrize(
    "body",
    [
        'data: {"choices":[{"delta":{"content":"partial"},"finish_reason":"stop"}]}\n\n',
        'data: {"choices":[{"delta":{"content":"partial"}}]}\n\ndata: [DONE]\n\n',
        'data: not-json\n\ndata: [DONE]\n\n',
    ],
)
def test_incomplete_or_malformed_stream_is_not_success(settings: Settings, body: str) -> None:
    with pytest.raises(LlmError) as caught:
        _run(settings, lambda _request: httpx2.Response(200, text=body))
    assert caught.value.code == "llm_unavailable"


def test_no_key_means_no_client(make_settings: Callable[..., Settings]) -> None:
    assert build_llm(make_settings(groq_api_key="")) is None
    assert build_llm(make_settings(groq_api_key=KEY, groq_model="")) is None
    assert build_llm(make_settings(groq_api_key=KEY)) is not None

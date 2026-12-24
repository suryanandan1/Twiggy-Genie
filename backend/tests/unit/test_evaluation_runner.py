"""Regression tests for the evaluation runner's observed HTTP workflow."""

import json
from typing import Any

import httpx2
import pytest

from scripts import run_evaluation as runner


def _stream(*events: tuple[str, dict[str, Any]]) -> httpx2.Response:
    text = "".join(f"event: {name}\ndata: {json.dumps(data)}\n\n" for name, data in events)
    return httpx2.Response(200, text=text)


def test_high_value_confirmation_and_usage_are_recorded(monkeypatch: pytest.MonkeyPatch) -> None:
    actions: list[dict[str, Any]] = []

    class Client:
        def __init__(self, **_kwargs: Any) -> None:
            pass

        def __enter__(self) -> "Client":
            return self

        def __exit__(self, *_args: Any) -> None:
            pass

    def request(_http: Any, method: str, path: str, **kwargs: Any) -> httpx2.Response:
        if path == "/api/eval/token":
            return httpx2.Response(200, json={"token": "test"})
        if path == "/api/agent/conversations":
            return httpx2.Response(200, json={"id": "chat"})
        if path.endswith("/messages"):
            return _stream(
                ("confirmation_request", {"preview_ref": "p", "step": "order", "total": 2100}),
                ("done", {"usage": {"tool_calls": 3, "input_tokens": 10}}),
            )
        if path.endswith("/confirmation"):
            action = kwargs["json"]
            actions.append(action)
            if action["step"] == "order":
                return _stream(
                    ("confirmation_request", {"preview_ref": "p", "step": "high_value", "total": 2100}),
                    ("done", {"usage": {"tool_calls": 1, "input_tokens": 2}}),
                )
            return _stream(("done", {"usage": {"tool_calls": 2, "output_tokens": 3}}))
        if path == "/api/cart":
            return httpx2.Response(200, json={"items": [], "issues": []})
        if path == "/api/orders":
            return httpx2.Response(200, json={"orders": [{"reference": "TG-TEST"}]})
        if path == "/api/orders/TG-TEST":
            return httpx2.Response(200, json={"status": "placed", "items": []})
        raise AssertionError((method, path))

    monkeypatch.setattr(runner.httpx2, "Client", Client)
    monkeypatch.setattr(runner, "request", request)
    result = runner.run_one("http://example", {"id": 1, "profile": {}, "expect": {}, "text": "order"}, 1)
    assert [action["step"] for action in actions] == ["order", "high_value"]
    assert actions[1]["total"] == 2100
    assert (result.tool_calls, result.input_tokens, result.output_tokens) == (6, 12, 3)
    assert result.orders == 1
    assert not result.success
    assert result.status.startswith("unverified:")

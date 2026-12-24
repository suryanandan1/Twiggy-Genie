"""The agent's connection to our own /mcp, with the official MCP client.

The agent is an ordinary MCP client: same URL, same tools, and the bearer
token of the user who sent the message. It has no private way into the
services, so every rule that protects external clients protects it too.
"""

import json
import logging
import ssl
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from functools import cache
from typing import Any

import anyio
import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types import Tool

logger = logging.getLogger(__name__)


class GatewayError(Exception):
    """The MCP server could not be reached or did not answer in time."""


@dataclass(frozen=True)
class ToolOutcome:
    ok: bool
    data: dict[str, Any] = field(default_factory=dict)
    code: str = ""
    message: str = ""

    @classmethod
    def refused(cls, code: str, message: str) -> "ToolOutcome":
        return cls(ok=False, code=code, message=message)


# Repeating these after a lost reply is harmless: they only read, set a fixed
# result, or carry an idempotency key.
_RETRYABLE = frozenset(
    {"search_restaurants", "get_menu", "view_cart", "track_order", "list_orders", "preview_order"}
)


class McpGateway:
    def __init__(self, client: Client, timeout_seconds: float) -> None:
        self._client = client
        self._timeout = timeout_seconds

    async def list_tools(self) -> list[Tool]:
        with anyio.fail_after(self._timeout):
            return list((await self._client.list_tools()).tools)

    async def call(self, name: str, arguments: dict[str, Any]) -> ToolOutcome:
        """Run one tool. A refusal is a normal outcome; only a technical
        failure is ``tool_unavailable``, after one retry where that is safe."""
        attempts = 2 if name in _RETRYABLE or arguments.get("idempotency_key") else 1
        for attempt in range(1, attempts + 1):
            try:
                with anyio.fail_after(self._timeout):
                    result = await self._client.call_tool(name, arguments)
            except Exception as exc:  # timeout, HTTP or protocol failure
                logger.warning(
                    "agent tool call failed",
                    extra={"tool": name, "attempt": attempt, "error_type": type(exc).__name__},
                )
                continue
            if not result.is_error:
                return ToolOutcome(ok=True, data=result.structured_content or {})
            return _refusal(result.content)
        return ToolOutcome.refused(
            "tool_unavailable", "This step did not work for a technical reason."
        )


def _refusal(content: list[Any]) -> ToolOutcome:
    try:
        error = json.loads(content[0].text)["error"]
        return ToolOutcome.refused(str(error["code"]), str(error["message"]))
    except (LookupError, AttributeError, TypeError, ValueError):
        return ToolOutcome.refused("tool_error", "The tool reported an error.")


@cache
def _tls() -> ssl.SSLContext:
    """Loading the certificates takes ~0.3 s: once per process, not per message."""
    return ssl.create_default_context()


@asynccontextmanager
async def connect(url: str, token: str, timeout_seconds: float) -> AsyncIterator[McpGateway]:
    """One connection per user message, closed at the end of the turn.

    Errors raised by the code INSIDE the block pass through unchanged; only a
    failure to connect becomes GatewayError.
    """
    connected = False
    try:
        async with (
            httpx2.AsyncClient(
                headers={"Authorization": f"Bearer {token}"},
                timeout=timeout_seconds,
                verify=_tls(),
            ) as http,
            Client(streamable_http_client(url, http_client=http)) as client,
        ):
            connected = True
            yield McpGateway(client, timeout_seconds)
    except Exception as exc:
        if connected:
            raise
        logger.warning("agent cannot reach /mcp", extra={"error_type": type(exc).__name__})
        raise GatewayError from None

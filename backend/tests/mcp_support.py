"""Helpers for the Phase 7 MCP tests.

Nothing here calls a tool function directly. ``live_server`` runs the real
app in a real uvicorn server on a free local port, and ``McpUser`` talks to
its /mcp with the OFFICIAL MCP client over Streamable HTTP. Each call opens
its own connection, as a separate client would.
"""

import asyncio
import contextlib
import json
import ssl
import threading
import time
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Any

import httpx2
import uvicorn
from fastapi import FastAPI
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types import CallToolResult

MODES = ("auto", "legacy")  # 2026-07-28 (no handshake) and the older initialize handshake

# The test server speaks plain http. Loading the TLS trust store for every new
# client would cost about 0.35 s each, so all of them share one empty context.
NO_TLS = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)


@contextlib.contextmanager
def live_server(app: FastAPI, port: int = 0) -> Iterator[str]:
    """Serve the app over real HTTP; yields its base URL."""
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 15
    while not server.started:
        if not thread.is_alive() or time.monotonic() > deadline:
            raise RuntimeError("the test server did not start")
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{server.servers[0].sockets[0].getsockname()[1]}"
    finally:
        server.should_exit = True
        thread.join(timeout=15)


@contextlib.asynccontextmanager
async def connect(url: str, token: str | None, mode: str = "auto"):
    headers = {"Authorization": f"Bearer {token}"} if token is not None else {}
    async with (
        httpx2.AsyncClient(headers=headers, timeout=30, verify=NO_TLS) as http,
        Client(streamable_http_client(f"{url}/mcp", http_client=http), mode=mode) as client,
    ):
        yield client


@dataclass(frozen=True)
class ToolFailure:
    code: str
    message: str
    raw: dict[str, Any]


def failure_of(result: CallToolResult) -> ToolFailure:
    assert result.is_error, result.structured_content
    assert result.structured_content is None
    error = json.loads(result.content[0].text)["error"]
    return ToolFailure(error["code"], error["message"], error)


@dataclass(frozen=True)
class McpUser:
    url: str
    token: str
    mode: str = "auto"

    def result(self, tool: str, **arguments: Any) -> CallToolResult:
        async def run() -> CallToolResult:
            async with connect(self.url, self.token, self.mode) as client:
                return await client.call_tool(tool, arguments)

        return asyncio.run(run())

    def ok(self, tool: str, **arguments: Any) -> dict[str, Any]:
        result = self.result(tool, **arguments)
        assert not result.is_error, result.content
        assert result.structured_content is not None
        assert json.loads(result.content[0].text) == result.structured_content
        return result.structured_content

    def refused(self, tool: str, **arguments: Any) -> ToolFailure:
        return failure_of(self.result(tool, **arguments))


def http_request(method: str, url: str, **options: Any) -> httpx2.Response:
    return httpx2.request(method, url, timeout=30, verify=NO_TLS, **options)


def raw_post(url: str, body: Any, headers: dict[str, str] | None = None) -> httpx2.Response:
    """A hand-made MCP request, for what the official client would never send."""
    base = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    return http_request("POST", f"{url}/mcp", json=body, headers={**base, **(headers or {})})


def rpc(method: str, **params: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}

"""The MCP server: the official SDK's ``Server``, mounted at exactly /mcp.

What happens to one ``tools/call``::

    POST /mcp + Authorization: Bearer <token>
      1. bearer check (auth.py): no valid token -> 401, nothing else runs
      2. SDK: Origin check, body size, JSON-RPC and protocol version
      3. _call_tool: find the tool, validate the arguments strictly
      4. load the user again from THIS request's token, open a session
      5. the handler (tools.py) calls one service
      6. result -> structured content + the same JSON as text

Transport choices (docs/DECISIONS.md D-056): stateless, so no
``Mcp-Session-Id`` exists that could be mixed up between users or lost on a
restart; and plain JSON responses, because no tool sends partial results.

The low-level ``Server`` is used rather than ``MCPServer`` because the
latter ignores unknown arguments. Here they must be refused (schemas.py).
"""

import json
import logging
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from datetime import datetime
from typing import Any

import anyio.to_thread
from mcp.server import Server
from mcp.server.auth.middleware.bearer_auth import BearerAuthBackend, RequireAuthMiddleware
from mcp.server.context import ServerRequestContext
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.exceptions import MCPError
from mcp_types import (
    INVALID_PARAMS,
    CallToolRequestParams,
    CallToolResult,
    ListToolsResult,
    PaginatedRequestParams,
    TextContent,
    Tool,
)
from pydantic import BaseModel
from pydantic.json_schema import GenerateJsonSchema, JsonSchemaMode
from starlette.middleware.authentication import AuthenticationMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app import __version__
from app.core.config import Settings
from app.core.errors import AppError
from app.core.logging import request_id_var
from app.core.tokens import TokenError
from app.db.session import session_scope
from app.mcp_server.auth import TwiggyTokenVerifier, request_token
from app.mcp_server.schemas import parse
from app.mcp_server.tools import TOOLS, TOOLS_BY_NAME, ToolCall, ToolSpec
from app.mcp_server.wording import SERVER_INSTRUCTIONS, for_mcp
from app.schemas.errors import ErrorBody, ErrorResponse
from app.services.auth_service import user_from_token

logger = logging.getLogger(__name__)

MCP_PATH = "/mcp"
MAX_REQUEST_BYTES = 256 * 1024  # tool arguments are tiny

Clock = Callable[[], datetime]


# ---------------------------------------------------------------------------
# Tool definitions (tools/list)
# ---------------------------------------------------------------------------


class _UntitledSchema(GenerateJsonSchema):
    def field_title_should_be_set(self, schema: Any) -> bool:
        return False  # "Dish Id" only repeats "dish_id"


def _json_schema(model: type[BaseModel], mode: JsonSchemaMode) -> dict[str, Any]:
    schema = model.model_json_schema(mode=mode, schema_generator=_UntitledSchema)
    schema.pop("title", None)
    schema.pop("description", None)  # the class docstring is for developers
    return for_mcp(schema)


def _definition(tool: ToolSpec) -> Tool:
    return Tool(
        name=tool.name,
        title=tool.title,
        description=tool.description,
        input_schema=_json_schema(tool.input_model, "validation"),
        output_schema=_json_schema(tool.output_model, "serialization"),
        annotations=tool.annotations,
    )


# Built once, from code only: no database text can reach a tool definition.
TOOL_DEFINITIONS: list[Tool] = [_definition(tool) for tool in TOOLS]
_INPUT_SCHEMAS = {tool.name: tool.input_schema for tool in TOOL_DEFINITIONS}


# ---------------------------------------------------------------------------
# Results
# ---------------------------------------------------------------------------


def _text(data: dict[str, Any]) -> list[TextContent]:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return [TextContent(type="text", text=text)]


def _success(output: BaseModel) -> CallToolResult:
    data = for_mcp(output.model_dump(mode="json"))
    return CallToolResult(content=_text(data), structured_content=data)


def _failure(code: str, message: str, details: list[Any] | None = None) -> CallToolResult:
    """A refused call: ``isError: true`` and the REST API's error format as text.

    Deliberately no structured content: it would have to match the tool's
    OUTPUT schema, and strict clients reject it when it does not.
    """
    error = ErrorBody(code=code, message=message, details=details, request_id=request_id_var.get())
    body = ErrorResponse(error=error).model_dump(mode="json", exclude_none=True)
    return CallToolResult(content=_text(for_mcp(body)), is_error=True)


# ---------------------------------------------------------------------------
# Running a tool
# ---------------------------------------------------------------------------


def run_tool(
    tool: ToolSpec, arguments: dict[str, Any], token: str, settings: Settings, now: datetime
) -> CallToolResult:
    """Validate, authenticate, call the service. Never raises."""
    started = time.perf_counter()
    user_id: str | None = None
    outcome = "ok"
    try:
        parsed = parse(tool.input_model, arguments)
        with session_scope() as session:
            user = user_from_token(session, token, settings)
            user_id = str(user.id)
            result = _success(tool.handler(ToolCall(session, user, settings, now), parsed))
    except TokenError as exc:  # logged out or disabled since the HTTP check
        outcome = "invalid_token"
        logger.info("MCP access token rejected", extra={"reason": exc.reason})
        result = _failure(outcome, "The access token is invalid or has expired.")
    except AppError as exc:
        outcome = exc.code
        result = _failure(exc.code, exc.message, exc.details)
    except Exception:
        outcome = "internal_error"
        logger.exception("MCP tool crashed", extra={"tool": tool.name})
        result = _failure(outcome, "Something went wrong on our side. Please try again.")
    # Never the arguments: they can hold a confirmation id.
    logger.info(
        "MCP tool called",
        extra={
            "tool": tool.name,
            "user_id": user_id,
            "outcome": outcome,
            "duration_ms": round((time.perf_counter() - started) * 1000, 1),
        },
    )
    return result


def build_mcp_server(settings: Settings, clock: Clock) -> Server:
    async def list_tools(
        _ctx: ServerRequestContext, _params: PaginatedRequestParams | None
    ) -> ListToolsResult:
        return ListToolsResult(tools=TOOL_DEFINITIONS)

    async def call_tool(ctx: ServerRequestContext, params: CallToolRequestParams) -> CallToolResult:
        tool = TOOLS_BY_NAME.get(params.name)
        if tool is None:
            raise MCPError(code=INVALID_PARAMS, message="Unknown tool. See tools/list.")
        # Services are synchronous (D-009): run them in a worker thread.
        return await anyio.to_thread.run_sync(
            run_tool, tool, params.arguments or {}, request_token(ctx), settings, clock()
        )

    return Server(
        "twiggy-genie",
        title="Twiggy Genie",
        version=__version__,
        instructions=SERVER_INSTRUCTIONS,
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        get_tool_input_schema=_INPUT_SCHEMAS.get,
    )


# ---------------------------------------------------------------------------
# HTTP
# ---------------------------------------------------------------------------


class McpEndpoint:
    """The ASGI app behind /mcp. ``running()`` is entered by the app's lifespan.

    The SDK's session manager can run only once, so each start builds a new one.
    """

    def __init__(self, settings: Settings, clock: Clock) -> None:
        self._settings = settings
        self._clock = clock
        self._app: ASGIApp | None = None

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        server = build_mcp_server(self._settings, self._clock)
        http_app = server.streamable_http_app(
            streamable_http_path=MCP_PATH,
            stateless_http=True,
            json_response=True,
            max_request_body_size=MAX_REQUEST_BYTES,
            transport_security=TransportSecuritySettings(
                # A browser page may only call from an origin we list. The Host
                # header is not checked: it depends on the hosting proxy, and
                # a rebinding attack would still fail on Origin and the token.
                validate_host=False,
                allowed_origins=self._settings.cors_origins,
            ),
        )
        self._app = AuthenticationMiddleware(
            RequireAuthMiddleware(http_app, required_scopes=[]),
            backend=BearerAuthBackend(TwiggyTokenVerifier(self._settings)),
        )
        try:
            async with server.session_manager.run():
                yield
        finally:
            self._app = None

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if self._app is None:
            raise RuntimeError("The MCP server is not running; start the app's lifespan first")
        await self._app(scope, receive, send)

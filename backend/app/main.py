"""FastAPI application entry point.

Run locally (from the backend/ folder)::

    uvicorn app.main:app --reload

``create_app()`` builds a fully configured app. Tests call it with their own
``Settings`` so they never depend on your local .env file.
"""

import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from starlette.routing import Route

from app import __version__
from app.agent.checkout import ConfirmationVault
from app.agent.llm import build_llm
from app.api.deps import get_now
from app.api.router import root_router
from app.core.config import Settings, get_settings
from app.core.errors import register_exception_handlers
from app.core.logging import setup_logging
from app.core.middleware import REQUEST_ID_HEADER, RequestContextMiddleware
from app.core.rate_limit import RateLimiters
from app.db.session import check_database_connection, dispose_db, init_db
from app.mcp_server.server import MCP_PATH, McpEndpoint

logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or get_settings()
    setup_logging(settings.log_level, settings.effective_log_format)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        # --- Startup: runs once, before the first request is served. -------
        logger.info(
            "starting Twiggy Genie backend",
            extra={
                "version": __version__,
                "environment": settings.app_env.value,
                "database": settings.safe_database_description,
            },
        )
        init_db(settings.database_url.get_secret_value())
        if not check_database_connection():
            # Start anyway: /health stays up and /ready reports the problem,
            # so the platform can tell "app broken" from "database down".
            logger.warning("database is not reachable at startup; /ready will return 503")

        app.state.llm = build_llm(settings)
        if app.state.llm is None:
            logger.warning("GROQ_API_KEY is not set: the agent answers 503")

        async with mcp_endpoint.running():
            yield  # The app serves requests while paused here.
            # Let replies that are still being written end and be saved.
            tasks = list(app.state.agent_tasks)
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        if app.state.llm is not None:
            await app.state.llm.aclose()

        # --- Shutdown: runs once, when the server stops. -------------------
        dispose_db()
        logger.info("Twiggy Genie backend stopped")

    app = FastAPI(
        title="Twiggy Genie API",
        version=__version__,
        description="AI-powered food ordering: REST API, ordering agent and remote MCP server.",
        lifespan=lifespan,
    )

    # Middleware added LAST runs FIRST. RequestContextMiddleware is added after
    # CORS so it wraps everything, giving every response (even rejected
    # preflights) a request id and an access-log line.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,  # explicit list, never "*"
        # The frontend sends a Bearer token header, not cookies, so
        # credentialed CORS is not needed (and stays off for safety).
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=[
            "Authorization",
            "Content-Type",
            "Idempotency-Key",
            REQUEST_ID_HEADER,
            # Sent by browser-based MCP clients (e.g. MCP Inspector, direct mode).
            "Mcp-Protocol-Version",
            "Mcp-Session-Id",
            "Mcp-Method",
            "Mcp-Name",
        ],
        # Retry-After tells the frontend how long to wait after a 429.
        expose_headers=[REQUEST_ID_HEADER, "Retry-After", "Idempotency-Replayed"],
        max_age=600,
    )
    app.add_middleware(RequestContextMiddleware)

    # Shared by the dependencies in app/api/deps.py. Each app gets its own
    # rate-limit counters (tests create a fresh app, so fresh counters).
    app.state.settings = settings
    app.state.rate_limiters = RateLimiters.from_settings(settings)
    # The ordering agent: the AI client (created at startup), confirmation
    # ids of open previews, and replies being written right now.
    app.state.llm = None
    app.state.confirmation_vault = ConfirmationVault()
    app.state.agent_tasks = set()

    register_exception_handlers(app)
    app.include_router(root_router)

    # The remote MCP server: a plain ASGI app at exactly /mcp (not a FastAPI
    # route, because the MCP SDK speaks HTTP itself). It uses the same clock
    # as the routes, including a test's override of get_now.
    mcp_endpoint = McpEndpoint(
        settings, clock=lambda: app.dependency_overrides.get(get_now, get_now)()
    )
    app.router.routes.append(Route(MCP_PATH, mcp_endpoint, include_in_schema=False))
    return app


app = create_app()

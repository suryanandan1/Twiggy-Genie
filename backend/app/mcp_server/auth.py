"""Bearer authentication for /mcp: the same tokens and checks as the REST API.

Every HTTP request to /mcp carries its own token and is checked on its own.
There is no MCP session that remembers a user, so nothing can be confused
between users, and a logout works on the very next request.

``TwiggyTokenVerifier`` plugs our ``user_from_token`` (signature, expiry,
user active, not logged out) into the SDK's bearer middleware, which answers
401 before any MCP message is read.
"""

import logging

import anyio.to_thread
from mcp.server.auth.middleware.bearer_auth import AuthenticatedUser
from mcp.server.auth.provider import AccessToken
from mcp.server.context import ServerRequestContext

from app.core.config import Settings
from app.core.tokens import TokenError
from app.db.session import session_scope
from app.services.auth_service import user_from_token

logger = logging.getLogger(__name__)


class TwiggyTokenVerifier:
    """Implements the SDK's ``TokenVerifier`` protocol."""

    def __init__(self, settings: Settings) -> None:
        self._settings = settings

    async def verify_token(self, token: str) -> AccessToken | None:
        # The database check is synchronous: run it in a worker thread.
        return await anyio.to_thread.run_sync(self._verify, token)

    def _verify(self, token: str) -> AccessToken | None:
        try:
            with session_scope() as session:
                user_id = str(user_from_token(session, token, self._settings).id)
        except TokenError as exc:
            # The reason is for our log only; the client just gets a 401.
            logger.info("MCP access token rejected", extra={"reason": exc.reason})
            return None
        return AccessToken(token=token, client_id=user_id, subject=user_id, scopes=[])


def request_token(ctx: ServerRequestContext) -> str:
    """The verified token of the HTTP request that carries THIS tool call.

    Read from the request itself, never from tool arguments or shared state.
    """
    user = ctx.request.scope.get("user") if ctx.request is not None else None
    if not isinstance(user, AuthenticatedUser):
        raise TokenError("no_authenticated_request")  # fail closed
    return user.access_token.token

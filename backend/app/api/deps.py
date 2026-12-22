"""Reusable FastAPI dependencies.

Usage in a route::

    @router.get("/things")
    def list_things(db: DbSession, user: CurrentUser) -> list[Thing]: ...

``CurrentUser`` is how a route says "this endpoint needs a logged-in user".
It reads the ``Authorization: Bearer <token>`` header, verifies the token
(app.services.auth_service.user_from_token) and returns the ``User`` row.
Routes must use THIS user, never a user id from the URL or the body.
"""

import logging
from datetime import datetime
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.rate_limit import RateLimiters
from app.core.tokens import TokenError
from app.db.session import get_db_session
from app.models import User
from app.services.auth_service import user_from_token
from app.utils.time import utc_now

logger = logging.getLogger(__name__)

DbSession = Annotated[Session, Depends(get_db_session)]

# auto_error=False: we raise our own 401 in the standard error format.
_bearer_scheme = HTTPBearer(
    auto_error=False,
    description="An access token from /api/auth/login, /api/auth/register or /api/eval/token.",
)


class NotAuthenticatedError(AppError):
    status_code = 401
    code = "not_authenticated"

    def __init__(self) -> None:
        super().__init__(
            "Log in first: send 'Authorization: Bearer <token>'.",
            headers={"WWW-Authenticate": "Bearer"},
        )


class InvalidTokenError(AppError):
    status_code = 401
    code = "invalid_token"

    def __init__(self) -> None:
        # One generic message whatever the reason (forged, expired, revoked...):
        # the reason goes to the server log only.
        super().__init__(
            "The access token is invalid or has expired. Log in again.",
            headers={"WWW-Authenticate": 'Bearer error="invalid_token"'},
        )


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_rate_limiters(request: Request) -> RateLimiters:
    return request.app.state.rate_limiters


def get_client_ip(request: Request) -> str:
    """The caller's IP, for rate limiting only (never logged).

    Behind a proxy, uvicorn's --proxy-headers (scripts/start.sh) puts the real
    client IP here, trusting only the proxies listed in FORWARDED_ALLOW_IPS.
    """
    return request.client.host if request.client else "unknown"


AppSettings = Annotated[Settings, Depends(get_app_settings)]
Limiters = Annotated[RateLimiters, Depends(get_rate_limiters)]
ClientIp = Annotated[str, Depends(get_client_ip)]


def get_current_user(
    db: DbSession,
    settings: AppSettings,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
) -> User:
    if credentials is None or not credentials.credentials:
        raise NotAuthenticatedError()
    try:
        return user_from_token(db, credentials.credentials, settings)
    except TokenError as exc:
        logger.info("access token rejected", extra={"reason": exc.reason})
        raise InvalidTokenError() from None


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_optional_user(
    db: DbSession,
    settings: AppSettings,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer_scheme)],
    request: Request,
) -> User | None:
    """For endpoints that also work without a login (the catalogue).

    No Authorization header -> anonymous (None). A header that is present but
    invalid is a 401, NOT anonymous: a broken token must never silently drop
    the user's allergy and diet rules from a search.
    """
    if credentials is None and "authorization" not in request.headers:
        return None
    return get_current_user(db, settings, credentials)


OptionalUser = Annotated[User | None, Depends(get_optional_user)]


def get_now() -> datetime:
    """The current time (UTC). A dependency so tests can freeze the clock."""
    return utc_now()


Now = Annotated[datetime, Depends(get_now)]

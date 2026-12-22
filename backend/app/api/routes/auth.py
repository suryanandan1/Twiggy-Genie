"""/api/auth: register, login, current account, logout.

Handlers only translate HTTP to service calls; the rules live in
app/services/auth_service.py.
"""

from fastapi import APIRouter, Response, status

from app.api.deps import AppSettings, ClientIp, CurrentUser, DbSession, Limiters
from app.schemas.auth import AccountOut, LoginRequest, RegisterRequest, TokenResponse
from app.schemas.errors import ErrorResponse
from app.services import auth_service

router = APIRouter(prefix="/api/auth", tags=["auth"])

_UNAUTHORIZED = {401: {"model": ErrorResponse, "description": "Missing or invalid token"}}


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    responses={
        409: {"model": ErrorResponse, "description": "Email already registered"},
        429: {"model": ErrorResponse, "description": "Too many sign-ups from this address"},
    },
)
def register(
    body: RegisterRequest,
    db: DbSession,
    settings: AppSettings,
    limiters: Limiters,
    client_ip: ClientIp,
) -> TokenResponse:
    """Create an account and return an access token for it."""
    return auth_service.register_user(db, body, settings, limiters, client_ip)


@router.post(
    "/login",
    responses={
        401: {"model": ErrorResponse, "description": "Invalid email or password"},
        403: {"model": ErrorResponse, "description": "Account disabled"},
        429: {"model": ErrorResponse, "description": "Too many attempts"},
    },
)
def login(
    body: LoginRequest,
    db: DbSession,
    settings: AppSettings,
    limiters: Limiters,
    client_ip: ClientIp,
) -> TokenResponse:
    """Exchange email and password for an access token."""
    return auth_service.login(db, body.email, body.password, settings, limiters, client_ip)


@router.get("/me", responses=_UNAUTHORIZED)
def me(user: CurrentUser) -> AccountOut:
    """The account the token belongs to."""
    return auth_service.account_out(user)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT, responses=_UNAUTHORIZED)
def logout(user: CurrentUser, db: DbSession) -> Response:
    """Revoke ALL of this user's access tokens (every device)."""
    auth_service.logout(db, user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)

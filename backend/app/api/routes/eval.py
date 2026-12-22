"""POST /api/eval/token: the evaluation harness entry point (AGENTS.md section 7).

Deliberately open: no login, email, password, admin key or CAPTCHA. It is
protected instead by input validation, a generous per-IP rate limit and by
what it creates: an ordinary user with no special rights.
"""

from fastapi import APIRouter

from app.api.deps import AppSettings, ClientIp, DbSession, Limiters
from app.schemas.errors import ErrorResponse
from app.schemas.eval import EvalTokenRequest, EvalTokenResponse
from app.services import eval_service

router = APIRouter(prefix="/api/eval", tags=["evaluation"])


@router.post(
    "/token",
    responses={
        422: {"model": ErrorResponse, "description": "Invalid profile"},
        429: {"model": ErrorResponse, "description": "Too many requests"},
        503: {"model": ErrorResponse, "description": "Restaurant catalogue not loaded"},
    },
)
def create_eval_token(
    body: EvalTokenRequest,
    db: DbSession,
    settings: AppSettings,
    limiters: Limiters,
    client_ip: ClientIp,
) -> EvalTokenResponse:
    """Create a fresh, isolated user with this profile and return its bearer token."""
    return eval_service.create_eval_user_token(db, body, settings, limiters, client_ip)

"""POST /api/eval/token: a fresh, isolated user for each evaluation request.

What one call does, in one database transaction:

1. creates a new ``User`` with ``account_type="eval"`` (no email, no
   password, no admin rights: the app has no admin role at all);
2. stores the requested profile after the same normalisation as everywhere
   else (diet synonyms, allergen words, city aliases, rupees -> paise);
3. sets the default delivery address to the city's reference point (policy
   P05: the mean of that city's restaurant coordinates). "Gurugram" is
   served from Delhi (D-016), so it gets Delhi's reference point;
4. returns a signed bearer token for that user.

No cart is created: carts belong to one user id, so a new user can never see
another evaluation user's cart. The token is the same kind of token as a
logged-in user's and will be accepted by /mcp (Phase 7).
"""

import logging

from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.rate_limit import RateLimiters
from app.models import User, UserProfile
from app.models.enums import AccountType
from app.schemas.eval import EvalTokenRequest, EvalTokenResponse
from app.schemas.profile import ProfileUpdate
from app.services.auth_service import issue_access_token
from app.services.profile_service import apply_profile_changes

logger = logging.getLogger(__name__)


def create_eval_user_token(
    session: Session,
    request: EvalTokenRequest,
    settings: Settings,
    limiters: RateLimiters,
    client_ip: str,
) -> EvalTokenResponse:
    limiters.eval_tokens.hit(client_ip)

    user = User(account_type=AccountType.EVAL, email=None, password_hash=None)
    user.profile = UserProfile()
    session.add(user)
    changes = ProfileUpdate(
        diet=request.diet,
        allergens=request.allergens,
        city=request.city,
        default_budget=request.budget,
    )
    try:
        apply_profile_changes(session, user, changes)
        session.commit()
    except Exception:
        session.rollback()
        raise

    logger.info("evaluation user created", extra={"user_id": str(user.id)})
    return EvalTokenResponse(token=issue_access_token(user, settings).token)

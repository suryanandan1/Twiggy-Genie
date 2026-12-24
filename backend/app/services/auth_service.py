"""Accounts: registration, login, logout and token verification.

Security rules implemented here (not in the routes, not in prompts):

- passwords are hashed with Argon2id and never stored, logged or returned;
- the user behind a request is ALWAYS the one named in a verified token;
  a user id sent by the client is never trusted;
- a token is accepted only if its signature, algorithm, issuer, audience,
  expiry and claims are valid AND the user still exists, is active, and has
  the same token version (logout bumps the version, revoking old tokens);
- login answers "invalid email or password" for every failure, takes about
  the same time whether or not the email exists, and is rate limited;
- logs carry user ids only: never emails, passwords, tokens or addresses.

``user_from_token`` is shared with the MCP server (Phase 7), so REST and MCP
apply exactly the same checks.
"""

import logging
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.core.passwords import hash_password, needs_rehash, spend_verification_time, verify_password
from app.core.rate_limit import RateLimiters
from app.core.tokens import IssuedToken, TokenError, create_access_token, decode_access_token
from app.db.session import begin_change
from app.models import User
from app.models.enums import AccountType
from app.schemas.auth import AccountOut, RegisterRequest, TokenResponse
from app.schemas.profile import ProfileUpdate
from app.services.profile_service import apply_profile_changes

logger = logging.getLogger(__name__)

PROFILE_FIELDS = ("diet", "allergens", "city", "default_budget", "address")


class EmailTakenError(AppError):
    status_code = 409
    code = "email_taken"

    def __init__(self) -> None:
        super().__init__("An account with this email already exists. Try logging in.")


class InvalidCredentialsError(AppError):
    status_code = 401
    code = "invalid_credentials"

    def __init__(self) -> None:
        # The same message for "no such email" and "wrong password", so the
        # login form cannot be used to find out who has an account.
        super().__init__("Invalid email or password.")


class AccountDisabledError(AppError):
    status_code = 403
    code = "account_disabled"

    def __init__(self) -> None:
        super().__init__("This account is disabled.")


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------


def issue_access_token(user: User, settings: Settings) -> IssuedToken:
    minutes = (
        settings.eval_token_expire_minutes
        if user.account_type is AccountType.EVAL
        else settings.access_token_expire_minutes
    )
    return create_access_token(
        user_id=user.id,
        token_version=user.token_version,
        account_type=user.account_type,
        settings=settings,
        lifetime=timedelta(minutes=minutes),
    )


def user_from_token(session: Session, token: str, settings: Settings) -> User:
    """Return the active user a valid token belongs to, or raise TokenError."""
    claims = decode_access_token(token, settings)
    user = session.get(User, claims.user_id)
    if user is None:
        raise TokenError("user_not_found")  # deleted account
    if not user.is_active:
        raise TokenError("user_disabled")
    if user.token_version != claims.token_version:
        raise TokenError("token_revoked")  # the user logged out since
    if user.account_type is not claims.account_type:
        raise TokenError("account_type_mismatch")
    return user


def account_out(user: User) -> AccountOut:
    return AccountOut(
        id=user.id,
        account_type=user.account_type,
        email=user.email,
        name=user.profile.display_name if user.profile else None,
        created_at=user.created_at,
    )


def token_response(user: User, settings: Settings) -> TokenResponse:
    issued = issue_access_token(user, settings)
    return TokenResponse(
        access_token=issued.token, expires_in=issued.expires_in, user=account_out(user)
    )


# ---------------------------------------------------------------------------
# Registration, login, logout
# ---------------------------------------------------------------------------


def email_is_registered(session: Session, email: str) -> bool:
    """A friendly early check. The database's UNIQUE constraint is the real
    guarantee: two sign-ups at the same moment can both pass this check."""
    return session.scalar(select(User.id).where(User.email == email)) is not None


def register_user(
    session: Session,
    request: RegisterRequest,
    settings: Settings,
    limiters: RateLimiters,
    client_ip: str,
) -> TokenResponse:
    limiters.registrations.hit(client_ip)
    if email_is_registered(session, request.email):
        raise EmailTakenError()

    password_hash = hash_password(request.password)  # slow, so before taking any lock
    begin_change(session)
    user = User(
        account_type=AccountType.REGISTERED, email=request.email, password_hash=password_hash
    )
    session.add(user)
    changes = ProfileUpdate.model_validate(
        {
            "name": request.name,
            **request.model_dump(include=set(PROFILE_FIELDS), exclude_unset=True),
        }
    )
    try:
        apply_profile_changes(session, user, changes)
        session.commit()
    except IntegrityError:
        # Two sign-ups with the same email at the same moment: the database's
        # UNIQUE constraint lets only one win.
        session.rollback()
        raise EmailTakenError() from None
    except Exception:
        session.rollback()
        raise
    logger.info("user registered", extra={"user_id": str(user.id)})
    return token_response(user, settings)


def login(
    session: Session,
    email: str,
    password: str,
    settings: Settings,
    limiters: RateLimiters,
    client_ip: str,
) -> TokenResponse:
    normalized_email = email.strip().lower()
    # Two limits: all attempts from one IP, and failures for one email from
    # one IP (so guessing one account's password is slow, but a stranger
    # cannot lock a real user out from somewhere else).
    limiters.login_attempts.hit(client_ip)
    failure_key = (client_ip, normalized_email)
    limiters.login_failures.check(failure_key)

    user = session.scalar(
        select(User).where(
            User.email == normalized_email, User.account_type == AccountType.REGISTERED
        )
    )
    if user is None or user.password_hash is None:
        spend_verification_time(password)  # same timing as a wrong password
        limiters.login_failures.record(failure_key)
        logger.info("login failed", extra={"reason": "unknown_account"})
        raise InvalidCredentialsError()
    if not verify_password(user.password_hash, password):
        limiters.login_failures.record(failure_key)
        logger.info("login failed", extra={"reason": "wrong_password", "user_id": str(user.id)})
        raise InvalidCredentialsError()
    # Only someone who knows the password learns that the account is disabled.
    if not user.is_active:
        raise AccountDisabledError()

    limiters.login_failures.reset(failure_key)
    if needs_rehash(user.password_hash):
        new_hash = hash_password(password)
        begin_change(session)
        user.password_hash = new_hash
        session.commit()
    logger.info("login succeeded", extra={"user_id": str(user.id)})
    return token_response(user, settings)


def logout(session: Session, user: User) -> None:
    """Revoke every token this user holds (on every device) at once."""
    begin_change(session)
    user.token_version += 1
    session.commit()
    logger.info("user logged out", extra={"user_id": str(user.id)})

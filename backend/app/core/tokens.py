"""Signed JWT access tokens: create and verify.

A token is three base64 parts, ``header.payload.signature``. Anyone can READ
the header and payload, so they hold no personal data (no email, no name),
only ids and timestamps. Nobody can CHANGE them without the secret key,
because the signature would no longer match.

Payload ("claims") of every token we issue::

    iss  who issued it          settings.jwt_issuer      (checked)
    aud  who it is for          settings.jwt_audience    (checked, exact match)
    sub  the user's id (UUID)                            (checked, must be a UUID)
    iat  issued at   nbf  not valid before   exp  expiry (all checked)
    jti  random token id (for logs and future revocation lists)
    ver  the user's token_version when issued   (compared with the database)
    acct "registered" or "eval"                 (compared with the database)
    use  "access"                               (checked)

``decode_access_token`` checks the signature with exactly ONE allowed
algorithm (so a token claiming ``"alg": "none"`` or another algorithm is
refused) and requires every claim above. It does not touch the database;
``app.services.auth_service.user_from_token`` adds the database checks
(user exists, is active, version and account type match).
"""

import secrets
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

import jwt

from app.core.config import Settings
from app.models.enums import AccountType
from app.utils.time import utc_now

TOKEN_USE_ACCESS = "access"  # noqa: S105 - a claim value, not a password
REQUIRED_CLAIMS = ("iss", "aud", "sub", "iat", "nbf", "exp", "jti", "ver", "acct", "use")


class TokenError(Exception):
    """The token is missing, malformed, forged, expired or not for us.

    ``reason`` is for server logs only; clients always get the same generic
    message, so they learn nothing about why a forged token failed.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class IssuedToken:
    token: str
    expires_at: datetime
    expires_in: int  # seconds


@dataclass(frozen=True)
class AccessTokenClaims:
    user_id: uuid.UUID
    token_version: int
    account_type: AccountType
    token_id: str
    expires_at: datetime


def create_access_token(
    *,
    user_id: uuid.UUID,
    token_version: int,
    account_type: AccountType,
    settings: Settings,
    lifetime: timedelta,
    now: datetime | None = None,
) -> IssuedToken:
    issued = (now or utc_now()).replace(microsecond=0)
    expires = issued + lifetime
    payload = {
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "sub": str(user_id),
        "iat": int(issued.timestamp()),
        "nbf": int(issued.timestamp()),
        "exp": int(expires.timestamp()),
        "jti": secrets.token_urlsafe(16),
        "ver": token_version,
        "acct": account_type.value,
        "use": TOKEN_USE_ACCESS,
    }
    token = jwt.encode(
        payload, settings.jwt_secret.get_secret_value(), algorithm=settings.jwt_algorithm
    )
    return IssuedToken(token=token, expires_at=expires, expires_in=int(lifetime.total_seconds()))


def decode_access_token(token: str, settings: Settings) -> AccessTokenClaims:
    """Verify a token and return its claims, or raise TokenError."""
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret.get_secret_value(),
            algorithms=[settings.jwt_algorithm],  # exactly one: no algorithm confusion
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={
                "require": list(REQUIRED_CLAIMS),
                "strict_aud": True,  # "aud" must equal ours, not merely contain it
                "enforce_minimum_key_length": True,
            },
        )
    except jwt.ExpiredSignatureError:
        raise TokenError("expired") from None
    except jwt.InvalidTokenError as exc:  # bad signature, alg, iss, aud, nbf, format...
        raise TokenError(type(exc).__name__) from None

    if payload["use"] != TOKEN_USE_ACCESS:
        raise TokenError("wrong_token_use")
    try:
        user_id = uuid.UUID(payload["sub"])
        account_type = AccountType(payload["acct"])
    except (ValueError, TypeError):
        raise TokenError("malformed_claims") from None
    version = payload["ver"]
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        raise TokenError("malformed_claims")
    return AccessTokenClaims(
        user_id=user_id,
        token_version=version,
        account_type=account_type,
        token_id=str(payload["jti"]),
        expires_at=datetime.fromtimestamp(payload["exp"], tz=UTC),
    )

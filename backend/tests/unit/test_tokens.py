"""JWT access tokens: creation and every way verification must fail."""

import uuid
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import jwt
import pytest

from app.core.config import Settings
from app.core.tokens import (
    REQUIRED_CLAIMS,
    TokenError,
    create_access_token,
    decode_access_token,
)
from app.models.enums import AccountType
from app.utils.time import utc_now

OTHER_SECRET = "another-secret-that-is-long-enough-for-hs256-0123456789"


@pytest.fixture
def issue(settings: Settings) -> Callable[..., str]:
    def _issue(**overrides: Any) -> str:
        values: dict[str, Any] = {
            "user_id": uuid.uuid4(),
            "token_version": 1,
            "account_type": AccountType.REGISTERED,
            "settings": settings,
            "lifetime": timedelta(minutes=5),
        }
        values.update(overrides)
        return create_access_token(**values).token

    return _issue


def _claims(settings: Settings, **overrides: Any) -> dict[str, Any]:
    now = int(utc_now().timestamp())
    claims: dict[str, Any] = {
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
        "sub": str(uuid.uuid4()),
        "iat": now,
        "nbf": now,
        "exp": now + 300,
        "jti": "abc",
        "ver": 1,
        "acct": "registered",
        "use": "access",
    }
    claims.update(overrides)
    return {k: v for k, v in claims.items() if v is not None}


def _sign(claims: dict[str, Any], settings: Settings, **kwargs: Any) -> str:
    key = kwargs.pop("key", settings.jwt_secret.get_secret_value())
    return jwt.encode(claims, key, algorithm=kwargs.pop("algorithm", "HS256"), **kwargs)


def _reason(token: str, settings: Settings) -> str:
    with pytest.raises(TokenError) as caught:
        decode_access_token(token, settings)
    return caught.value.reason


def test_round_trip_returns_the_claims(settings: Settings) -> None:
    user_id = uuid.uuid4()
    issued = create_access_token(
        user_id=user_id,
        token_version=3,
        account_type=AccountType.EVAL,
        settings=settings,
        lifetime=timedelta(minutes=30),
    )
    claims = decode_access_token(issued.token, settings)
    assert claims.user_id == user_id
    assert claims.token_version == 3
    assert claims.account_type is AccountType.EVAL
    assert issued.expires_in == 1800
    assert claims.expires_at == issued.expires_at


def test_token_payload_holds_no_personal_data(issue: Callable[..., str]) -> None:
    payload = jwt.decode(issue(), options={"verify_signature": False})
    assert set(payload) == set(REQUIRED_CLAIMS)
    assert payload["use"] == "access"


def test_header_names_only_the_configured_algorithm(issue: Callable[..., str]) -> None:
    assert jwt.get_unverified_header(issue()) == {"alg": "HS256", "typ": "JWT"}


def test_expired_token_is_rejected(issue: Callable[..., str], settings: Settings) -> None:
    token = issue(now=utc_now() - timedelta(minutes=10), lifetime=timedelta(minutes=5))
    assert _reason(token, settings) == "expired"


def test_token_not_yet_valid_is_rejected(settings: Settings) -> None:
    future = int(utc_now().timestamp()) + 600
    token = _sign(_claims(settings, nbf=future, iat=future, exp=future + 300), settings)
    assert _reason(token, settings) in {"ImmatureSignatureError", "InvalidIssuedAtError"}


def test_tampered_payload_fails_the_signature(
    issue: Callable[..., str], settings: Settings
) -> None:
    header, _payload, signature = issue().split(".")
    forged_claims = _claims(settings, sub=str(uuid.uuid4()))
    forged_payload = jwt.encode(forged_claims, "x" * 32, algorithm="HS256").split(".")[1]
    assert _reason(f"{header}.{forged_payload}.{signature}", settings) == "InvalidSignatureError"


def test_tampered_signature_is_rejected(issue: Callable[..., str], settings: Settings) -> None:
    token = issue()
    flipped = token[:-2] + ("A" if token[-2] != "A" else "B") + token[-1]
    assert _reason(flipped, settings) in {"InvalidSignatureError", "DecodeError"}


def test_token_signed_with_another_secret_is_rejected(settings: Settings) -> None:
    token = _sign(_claims(settings), settings, key=OTHER_SECRET)
    assert _reason(token, settings) == "InvalidSignatureError"


def test_alg_none_token_is_rejected(settings: Settings) -> None:
    token = jwt.encode(_claims(settings), None, algorithm="none")
    assert _reason(token, settings) == "InvalidAlgorithmError"


@pytest.mark.filterwarnings("ignore:The HMAC key is")  # the attacker's token, not ours
def test_token_with_a_different_hmac_algorithm_is_rejected(settings: Settings) -> None:
    # Even signed with the right secret: only the configured algorithm counts.
    token = _sign(_claims(settings), settings, algorithm="HS512")
    assert _reason(token, settings) == "InvalidAlgorithmError"


@pytest.mark.parametrize(
    ("claim", "value", "reason"),
    [
        ("iss", "someone-else", "InvalidIssuerError"),
        ("aud", "another-api", "InvalidAudienceError"),
        ("aud", ["twiggy-genie-api", "another-api"], "InvalidAudienceError"),
    ],
)
def test_wrong_issuer_or_audience_is_rejected(
    settings: Settings, claim: str, value: Any, reason: str
) -> None:
    token = _sign(_claims(settings, **{claim: value}), settings)
    assert _reason(token, settings) == reason


@pytest.mark.parametrize("claim", REQUIRED_CLAIMS)
def test_every_required_claim_must_be_present(settings: Settings, claim: str) -> None:
    claims = _claims(settings)
    del claims[claim]
    assert _reason(_sign(claims, settings), settings) == "MissingRequiredClaimError"


@pytest.mark.parametrize(
    ("claim", "value"),
    [
        ("use", "refresh"),
        ("sub", "not-a-uuid"),
        ("acct", "admin"),
        ("ver", 0),
        ("ver", True),
        ("ver", "1"),
    ],
)
def test_malformed_claims_are_rejected(settings: Settings, claim: str, value: Any) -> None:
    token = _sign(_claims(settings, **{claim: value}), settings)
    assert _reason(token, settings) in {"wrong_token_use", "malformed_claims"}


@pytest.mark.parametrize("garbage", ["", "abc", "a.b.c", "Bearer x.y.z", "é" * 10])
def test_garbage_is_rejected(settings: Settings, garbage: str) -> None:
    with pytest.raises(TokenError):
        decode_access_token(garbage, settings)


def test_secret_shorter_than_the_hash_is_refused_by_settings(
    make_settings: Callable[..., Settings],
) -> None:
    with pytest.raises(ValueError, match="at least 64 bytes long for HS512"):
        make_settings(jwt_algorithm="HS512", jwt_secret="x" * 40)

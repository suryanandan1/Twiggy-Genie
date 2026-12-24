"""Attacks on authentication and per-user isolation, through the real API.

Covers: forged, tampered, expired and replayed tokens; tokens of deleted,
disabled or logged-out users; trying to reach another user's data; trying
to escalate privileges through request bodies; and secrets in logs.
"""

import io
import logging
import re
import uuid
from collections.abc import Callable
from datetime import timedelta

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.logging import TextFormatter
from app.core.tokens import create_access_token
from app.main import create_app
from app.models import User
from app.models.enums import AccountType
from app.utils.time import utc_now
from tests.api_support import (
    GOOD_PASSWORD,
    bearer,
    error_code,
    eval_token,
    register,
    register_token,
    unique_email,
)


def _me(client: TestClient, token: str) -> object:
    return client.get("/api/auth/me", headers=bearer(token))


def _user_id(client: TestClient, token: str) -> uuid.UUID:
    return uuid.UUID(client.get("/api/auth/me", headers=bearer(token)).json()["id"])


def _assert_rejected(response: object) -> None:
    assert response.status_code == 401  # type: ignore[attr-defined]
    assert error_code(response) == "invalid_token"  # type: ignore[arg-type]
    assert response.headers["WWW-Authenticate"].startswith("Bearer")  # type: ignore[attr-defined]
    # One generic message: nothing about WHY the token failed.
    assert response.json()["error"]["message"] == (  # type: ignore[attr-defined]
        "The access token is invalid or has expired. Log in again."
    )


# --- forged and broken tokens ----------------------------------------------


def test_token_signed_with_another_secret_is_rejected(api: TestClient, settings: Settings) -> None:
    user_id = _user_id(api, register_token(api))
    forged_settings = settings.model_copy(
        update={"jwt_secret": settings.jwt_secret.__class__("attacker-secret-" + "x" * 40)}
    )
    forged = create_access_token(
        user_id=user_id,
        token_version=1,
        account_type=AccountType.REGISTERED,
        settings=forged_settings,
        lifetime=timedelta(minutes=5),
    )
    _assert_rejected(_me(api, forged.token))


def test_payload_swapped_to_another_user_is_rejected(api: TestClient) -> None:
    victim_id = _user_id(api, register_token(api))
    header, payload, signature = register_token(api).split(".")
    claims = jwt.decode(f"{header}.{payload}.{signature}", options={"verify_signature": False})
    claims["sub"] = str(victim_id)
    new_payload = jwt.encode(claims, "irrelevant-key-" + "x" * 32, algorithm="HS256").split(".")[1]
    _assert_rejected(_me(api, f"{header}.{new_payload}.{signature}"))


def test_alg_none_token_is_rejected(api: TestClient) -> None:
    token = register_token(api)
    claims = jwt.decode(token, options={"verify_signature": False})
    _assert_rejected(_me(api, jwt.encode(claims, None, algorithm="none")))


def test_expired_token_is_rejected(api: TestClient, settings: Settings) -> None:
    user_id = _user_id(api, register_token(api))
    expired = create_access_token(
        user_id=user_id,
        token_version=1,
        account_type=AccountType.REGISTERED,
        settings=settings,
        lifetime=timedelta(minutes=5),
        now=utc_now() - timedelta(hours=1),
    )
    _assert_rejected(_me(api, expired.token))


def test_token_for_another_audience_or_issuer_is_rejected(
    api: TestClient, settings: Settings
) -> None:
    user_id = _user_id(api, register_token(api))
    for change in ({"jwt_audience": "some-other-api"}, {"jwt_issuer": "someone-else"}):
        other = settings.model_copy(update=change)
        token = create_access_token(
            user_id=user_id,
            token_version=1,
            account_type=AccountType.REGISTERED,
            settings=other,
            lifetime=timedelta(minutes=5),
        ).token
        _assert_rejected(_me(api, token))


def test_token_for_a_user_that_never_existed_is_rejected(
    api: TestClient, settings: Settings
) -> None:
    token = create_access_token(
        user_id=uuid.uuid4(),
        token_version=1,
        account_type=AccountType.REGISTERED,
        settings=settings,
        lifetime=timedelta(minutes=5),
    ).token
    _assert_rejected(_me(api, token))


def test_claiming_a_different_account_type_is_rejected(api: TestClient, settings: Settings) -> None:
    eval_user = _user_id(api, eval_token(api))
    token = create_access_token(
        user_id=eval_user,
        token_version=1,
        account_type=AccountType.REGISTERED,
        settings=settings,
        lifetime=timedelta(minutes=5),
    ).token
    _assert_rejected(_me(api, token))


@pytest.mark.parametrize(
    "header",
    [
        "Bearer",
        "Bearer ",
        "Basic dXNlcjpwYXNz",
        "Token abc",
        "bearer",
        "Bearer a.b.c",
        "Bearer " + "A" * 5000,
    ],
)
def test_malformed_authorization_headers_are_rejected(api: TestClient, header: str) -> None:
    response = api.get("/api/profile", headers={"Authorization": header})
    assert response.status_code == 401
    assert error_code(response) in {"not_authenticated", "invalid_token"}


def test_token_in_query_string_is_not_accepted(api: TestClient) -> None:
    token = register_token(api)
    assert api.get(f"/api/profile?access_token={token}").status_code == 401
    assert api.get(f"/api/profile?token={token}").status_code == 401


# --- users that are gone, disabled or logged out ----------------------------


def test_deleted_users_token_is_rejected(api: TestClient, migrated_engine: Engine) -> None:
    token = register_token(api)
    user_id = _user_id(api, token)
    with Session(migrated_engine) as session:
        session.execute(delete(User).where(User.id == user_id))
        session.commit()
    _assert_rejected(_me(api, token))


def test_disabled_users_token_is_rejected(api: TestClient, migrated_engine: Engine) -> None:
    token = eval_token(api)
    with Session(migrated_engine) as session:
        session.execute(update(User).where(User.id == _user_id(api, token)).values(is_active=False))
        session.commit()
    _assert_rejected(_me(api, token))
    _assert_rejected(api.get("/api/profile", headers=bearer(token)))


def test_token_from_before_logout_cannot_be_replayed(api: TestClient) -> None:
    token = register_token(api)
    assert api.post("/api/auth/logout", headers=bearer(token)).status_code == 204
    _assert_rejected(_me(api, token))
    _assert_rejected(api.patch("/api/profile", headers=bearer(token), json={"diet": "veg"}))
    _assert_rejected(api.post("/api/auth/logout", headers=bearer(token)))


# --- cross-user access ------------------------------------------------------


def test_users_only_ever_see_and_change_their_own_profile(api: TestClient) -> None:
    alice = register_token(api, name="Alice", city="Delhi")
    bob = eval_token(api, diet="nonveg", allergens=["egg"], city="Mumbai", budget=900)

    assert (
        api.patch("/api/profile", headers=bearer(alice), json={"diet": "jain"}).status_code == 200
    )
    bob_profile = api.get("/api/profile", headers=bearer(bob)).json()
    assert (bob_profile["diet"], bob_profile["city"], bob_profile["allergens"]) == (
        "nonveg",
        "Mumbai",
        ["egg"],
    )
    alice_profile = api.get("/api/profile", headers=bearer(alice)).json()
    assert (alice_profile["name"], alice_profile["diet"]) == ("Alice", "jain")


def test_user_id_in_the_body_or_query_cannot_redirect_a_request(api: TestClient) -> None:
    alice = register_token(api, name="Alice")
    bob = register_token(api, name="Bob")
    bob_id = str(_user_id(api, bob))

    body = {"user_id": bob_id, "name": "Hacked"}
    assert api.patch("/api/profile", headers=bearer(alice), json=body).status_code == 422
    query = api.patch(f"/api/profile?user_id={bob_id}", headers=bearer(alice), json={"name": "X"})
    assert query.status_code == 200
    assert api.get("/api/profile", headers=bearer(bob)).json()["name"] == "Bob"
    assert api.get("/api/profile", headers=bearer(alice)).json()["name"] == "X"


# Ids allowed in a URL. ``{restaurant_id}`` and ``{dish_id}`` name PUBLIC
# catalogue rows, the same for every user. ``{item_id}`` is a line of the
# CALLER'S OWN active cart: the cart comes from the token and the item is
# looked up only inside it, so another user's item id is "not found"
# (tests/security/test_cart_security.py). ``{reference}`` is an order
# reference looked up only among the CALLER'S OWN orders, so another user's
# reference is "not found" (tests/security/test_order_security.py).
# ``{conversation_id}`` is looked up only among the CALLER'S OWN conversations
# (tests/security/test_agent_security.py).
# Anything else in a URL (a user id, a cart id) must be resolved from the
# token instead, or be checked against the owner and get its own test
# before it is added here.
PUBLIC_PATH_PARAMETERS = {
    "{restaurant_id}",
    "{dish_id}",
    "{item_id}",
    "{reference}",
    "{conversation_id}",
}


def test_no_route_takes_a_user_id_from_the_url(app_routes: list[str]) -> None:
    for path in app_routes:
        parameters = set(re.findall(r"\{[^}]*\}", path))
        assert parameters <= PUBLIC_PATH_PARAMETERS, f"{path} takes a private id from the URL"


@pytest.fixture
def app_routes(app: object) -> list[str]:
    return [p for p in app.openapi()["paths"] if p.startswith("/api/")]  # type: ignore[attr-defined]


# --- privilege escalation ---------------------------------------------------


def test_registration_cannot_create_privileged_or_eval_accounts(api: TestClient) -> None:
    for field, value in (
        ("account_type", "eval"),
        ("is_active", True),
        ("is_admin", True),
        ("role", "admin"),
        ("token_version", 99),
    ):
        response = register(api, **{field: value})
        assert response.status_code == 422, field


def test_eval_token_cannot_be_turned_into_a_password_login(
    api: TestClient, migrated_engine: Engine
) -> None:
    token = eval_token(api)
    attempt = api.patch(
        "/api/profile", headers=bearer(token), json={"email": "x@example.com", "password": "p" * 12}
    )
    assert attempt.status_code == 422
    with Session(migrated_engine) as session:
        user = session.get(User, _user_id(api, token))
        assert user is not None
        assert (user.email, user.password_hash, user.account_type) == (None, None, AccountType.EVAL)


def test_mass_registration_cannot_overwrite_an_existing_account(api: TestClient) -> None:
    email = unique_email()
    original = register(api, email=email, password=GOOD_PASSWORD).json()["user"]["id"]
    takeover = register(api, email=email, password="a different passphrase")
    assert takeover.status_code == 409
    login = api.post("/api/auth/login", json={"email": email, "password": GOOD_PASSWORD})
    assert login.json()["user"]["id"] == original


# --- secrets never reach the logs -------------------------------------------


@pytest.fixture
def logged_client(served_catalog: dict, make_settings: Callable[..., Settings]):  # type: ignore[no-untyped-def]
    with TestClient(
        create_app(make_settings(log_level="INFO")), raise_server_exceptions=False
    ) as c:
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(TextFormatter())
        logging.getLogger().addHandler(handler)
        try:
            yield c, stream
        finally:
            logging.getLogger().removeHandler(handler)


def test_logs_contain_no_passwords_tokens_emails_or_addresses(logged_client) -> None:  # type: ignore[no-untyped-def]
    client, stream = logged_client
    email = unique_email()
    secret_street = "221B Secret Street"
    response = register(client, email=email, city="Bengaluru", address={"line1": secret_street})
    token = response.json()["access_token"]
    client.post("/api/auth/login", json={"email": email, "password": "wrong-password-123"})
    client.post("/api/auth/login", json={"email": email, "password": GOOD_PASSWORD})
    client.get("/api/profile", headers=bearer(token))
    client.get("/api/profile", headers=bearer(token[:-3] + "abc"))
    eval_response = client.post(
        "/api/eval/token", json={"diet": "veg", "allergens": ["peanuts"], "city": "Delhi"}
    )
    client.post("/api/auth/logout", headers=bearer(token))

    logs = stream.getvalue()
    assert "user registered" in logs  # the handler really captured our events
    assert "access token rejected" in logs
    assert "login failed" in logs
    for secret in (
        GOOD_PASSWORD,
        "wrong-password-123",
        email,
        email.split("@")[0],
        secret_street,
        token,
        token.split(".")[2],
        eval_response.json()["token"],
    ):
        assert secret not in logs, f"leaked into logs: {secret[:12]}..."

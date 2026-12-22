"""POST /api/auth/register, /login, /logout and GET /api/auth/me, end to end."""

from collections.abc import Callable
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.models import User
from app.models.enums import AccountType
from tests.api_support import GOOD_PASSWORD, bearer, error_code, register, unique_email


def _login(client: TestClient, email: str, password: str = GOOD_PASSWORD) -> Any:
    return client.post("/api/auth/login", json={"email": email, "password": password})


# --- registration -----------------------------------------------------------


def test_register_returns_a_token_and_the_account(api: TestClient, migrated_engine: Engine) -> None:
    email = unique_email()
    response = register(api, email=email.upper(), name="  Asha Rao ")
    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"access_token", "token_type", "expires_in", "user"}
    assert body["token_type"] == "bearer"
    assert body["expires_in"] == 60 * 60
    assert body["user"]["email"] == email  # stored lower-case
    assert body["user"]["name"] == "Asha Rao"
    assert body["user"]["account_type"] == "registered"

    with Session(migrated_engine) as session:
        user = session.scalars(select(User).where(User.email == email)).one()
        assert user.password_hash is not None
        assert user.password_hash.startswith("$argon2id$")
        assert str(user.id) == body["user"]["id"]


def test_register_never_returns_the_password_or_its_hash(api: TestClient) -> None:
    text = register(api).text
    assert GOOD_PASSWORD not in text
    assert "argon2" not in text
    assert "password" not in text


def test_register_with_full_profile(api: TestClient, served_catalog: dict) -> None:
    token = register(
        api,
        diet="eggetarian",
        allergens=["Peanuts", "milk", "sesame"],
        city="Bangalore",
        default_budget=750.5,
        address={
            "label": "Work",
            "line1": "1 MG Road",
            "pincode": "560001",
            "lat": 12.98,
            "lng": 77.6,
        },
    ).json()["access_token"]
    profile = api.get("/api/profile", headers=bearer(token)).json()
    assert profile["diet"] == "eggetarian"
    assert profile["allergens"] == ["dairy", "peanut"]
    assert profile["untracked_allergens"] == ["sesame"]
    assert profile["city"] == "Bengaluru"
    assert profile["default_budget"] == 750.5
    assert profile["default_budget_paise"] == 75050
    assert profile["delivery_address"]["label"] == "Work"
    assert profile["delivery_address"]["location_source"] == "user_provided"


def test_register_with_city_only_gets_the_reference_address(
    api: TestClient, served_catalog: dict
) -> None:
    token = register(api, city="Delhi").json()["access_token"]
    address = api.get("/api/profile", headers=bearer(token)).json()["delivery_address"]
    assert (address["lat"], address["lng"]) == served_catalog["Delhi"]
    assert address["location_source"] == "city_reference"


def test_duplicate_email_is_rejected_case_insensitively(api: TestClient) -> None:
    email = unique_email()
    assert register(api, email=email).status_code == 201
    response = register(api, email=f"  {email.upper()}  ")
    assert response.status_code == 409
    assert error_code(response) == "email_taken"


def test_invalid_registration_is_422_and_creates_nothing(
    api: TestClient, migrated_engine: Engine
) -> None:
    email = unique_email()
    for bad in (
        {"email": "not-an-email"},
        {"email": email, "password": "short"},
        {"email": email, "password": "password123"},
        {"email": email, "city": "Atlantis"},
        {"email": email, "diet": "vegan"},
        {"email": email, "default_budget": -10},
        {"email": email, "account_type": "eval"},
    ):
        response = register(api, **bad)
        assert response.status_code == 422, bad
        assert error_code(response) == "validation_error"
    with Session(migrated_engine) as session:
        assert session.scalar(select(User).where(User.email == email)) is None


def test_register_in_a_city_without_restaurants_creates_nothing(
    api: TestClient, migrated_engine: Engine
) -> None:
    email = unique_email()
    response = register(api, email=email, city="Pune")
    assert response.status_code == 422
    assert error_code(response) == "city_not_served"
    with Session(migrated_engine) as session:  # the transaction was rolled back
        assert session.scalar(select(User).where(User.email == email)) is None


# --- login ------------------------------------------------------------------


def test_login_with_correct_password(api: TestClient) -> None:
    email = unique_email()
    register(api, email=email)
    response = _login(api, f" {email.upper()} ")
    assert response.status_code == 200
    token = response.json()["access_token"]
    me = api.get("/api/auth/me", headers=bearer(token)).json()
    assert me["email"] == email


def test_wrong_password_and_unknown_email_get_the_same_answer(api: TestClient) -> None:
    email = unique_email()
    register(api, email=email)
    wrong = _login(api, email, "not the password")
    unknown = _login(api, unique_email())
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json()["error"]["message"] == unknown.json()["error"]["message"]
    assert error_code(wrong) == error_code(unknown) == "invalid_credentials"


def test_disabled_account_is_told_only_with_the_right_password(
    api: TestClient, migrated_engine: Engine
) -> None:
    email = unique_email()
    register(api, email=email)
    with Session(migrated_engine) as session:
        session.execute(update(User).where(User.email == email).values(is_active=False))
        session.commit()
    assert error_code(_login(api, email, "wrong password!")) == "invalid_credentials"
    response = _login(api, email)
    assert response.status_code == 403
    assert error_code(response) == "account_disabled"


def test_eval_users_cannot_log_in_with_a_password(api: TestClient) -> None:
    # Eval users have no email/password; the login query only looks at
    # registered accounts, so nothing about them can be guessed.
    assert _login(api, "eval@example.com").status_code == 401


def test_login_body_is_validated(api: TestClient) -> None:
    assert api.post("/api/auth/login", json={"email": "a@b.co"}).status_code == 422
    assert api.post("/api/auth/login", json={"email": "", "password": "x"}).status_code == 422
    long = {"email": "a@b.co", "password": "x" * 129}
    assert api.post("/api/auth/login", json=long).status_code == 422


# --- me / logout ------------------------------------------------------------


def test_me_requires_a_token(api: TestClient) -> None:
    response = api.get("/api/auth/me")
    assert response.status_code == 401
    assert error_code(response) == "not_authenticated"
    assert response.headers["WWW-Authenticate"] == "Bearer"


def test_logout_revokes_every_token_of_the_user(api: TestClient) -> None:
    email = unique_email()
    first = register(api, email=email).json()["access_token"]
    second = _login(api, email).json()["access_token"]
    assert api.post("/api/auth/logout", headers=bearer(first)).status_code == 204
    for token in (first, second):
        response = api.get("/api/auth/me", headers=bearer(token))
        assert response.status_code == 401
        assert error_code(response) == "invalid_token"
    # Logging in again works and gives a token with the new version.
    third = _login(api, email).json()["access_token"]
    assert api.get("/api/auth/me", headers=bearer(third)).status_code == 200


def test_logout_requires_a_valid_token(api: TestClient) -> None:
    assert api.post("/api/auth/logout").status_code == 401
    assert api.post("/api/auth/logout", headers=bearer("x.y.z")).status_code == 401


# --- rate limits ------------------------------------------------------------


def _client(make_settings: Callable[..., Settings], **limits: int) -> TestClient:
    return TestClient(create_app(make_settings(**limits)), raise_server_exceptions=False)


def test_repeated_wrong_passwords_are_throttled_per_account(
    served_catalog: dict, make_settings: Callable[..., Settings]
) -> None:
    with _client(make_settings, login_failures_per_account=3) as client:
        email = unique_email()
        register(client, email=email)
        for _ in range(3):
            assert _login(client, email, "wrong password!").status_code == 401
        blocked = _login(client, email)  # even the right password waits now
        assert blocked.status_code == 429
        assert error_code(blocked) == "rate_limited"
        assert 1 <= int(blocked.headers["Retry-After"]) <= 900
        # Another account from the same IP is not affected.
        other = unique_email()
        register(client, email=other)
        assert _login(client, other).status_code == 200


def test_successful_login_resets_the_failure_count(
    served_catalog: dict, make_settings: Callable[..., Settings]
) -> None:
    with _client(make_settings, login_failures_per_account=2) as client:
        email = unique_email()
        register(client, email=email)
        # 3 failures in total, but never 2 in a row: each success resets the count.
        for _ in range(3):
            assert _login(client, email, "wrong password!").status_code == 401
            assert _login(client, email).status_code == 200


def test_login_attempts_per_ip_are_limited(
    served_catalog: dict, make_settings: Callable[..., Settings]
) -> None:
    with _client(make_settings, login_attempts_per_minute=4) as client:
        email = unique_email()
        register(client, email=email)
        codes = [_login(client, email).status_code for _ in range(6)]
        assert codes == [200, 200, 200, 200, 429, 429]


def test_registrations_per_ip_are_limited(
    served_catalog: dict, make_settings: Callable[..., Settings]
) -> None:
    with _client(make_settings, registrations_per_hour=2) as client:
        codes = [register(client).status_code for _ in range(3)]
        assert codes == [201, 201, 429]


def test_registered_account_type_is_stored(api: TestClient, migrated_engine: Engine) -> None:
    email = unique_email()
    register(api, email=email)
    with Session(migrated_engine) as session:
        user = session.scalars(select(User).where(User.email == email)).one()
        assert user.account_type is AccountType.REGISTERED
        assert user.token_version == 1
        assert user.is_active


def test_login_upgrades_an_old_password_hash(api: TestClient, migrated_engine: Engine) -> None:
    from argon2 import PasswordHasher

    email = unique_email()
    register(api, email=email)
    weak = PasswordHasher(time_cost=1, memory_cost=8192, parallelism=1).hash(GOOD_PASSWORD)
    with Session(migrated_engine) as session:
        session.execute(update(User).where(User.email == email).values(password_hash=weak))
        session.commit()
    assert _login(api, email).status_code == 200
    with Session(migrated_engine) as session:
        stored = session.scalars(select(User.password_hash).where(User.email == email)).one()
    assert stored.startswith("$argon2id$v=19$m=65536,t=3,p=4$")


def test_simultaneous_sign_ups_with_one_email_give_409_not_500(
    api: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two sign-ups at the same moment can both pass the "email free?" check.
    The database's UNIQUE constraint must then turn the loser into a clean
    409. Simulated by making the early check miss an existing account."""
    from app.services import auth_service

    email = unique_email()
    assert register(api, email=email).status_code == 201
    monkeypatch.setattr(auth_service, "email_is_registered", lambda _session, _email: False)
    response = register(api, email=email)
    assert response.status_code == 409
    assert error_code(response) == "email_taken"


def test_password_errors_point_at_the_password_field(api: TestClient) -> None:
    email = unique_email()
    response = register(api, email=email, password=f"my {email.split('@')[0]} pass")
    assert response.status_code == 422
    assert response.json()["error"]["details"][0]["field"] == "body.password"

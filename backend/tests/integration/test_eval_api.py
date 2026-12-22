"""POST /api/eval/token: the mandatory evaluation contract (AGENTS.md section 7)."""

import uuid
from collections.abc import Callable
from typing import Any

import jwt
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.main import create_app
from app.models import Cart, User
from app.models.enums import AccountType
from tests.api_support import bearer, error_code, eval_token

EXAMPLE = {"diet": "veg", "allergens": ["peanuts"], "city": "Gurugram", "budget": 500}


def test_example_request_returns_exactly_a_token(api: TestClient) -> None:
    response = api.post("/api/eval/token", json=EXAMPLE)
    assert response.status_code == 200
    body = response.json()
    assert list(body) == ["token"]
    assert isinstance(body["token"], str)
    assert body["token"].count(".") == 2  # a JWT


def test_token_is_a_working_bearer_token_with_the_supplied_profile(
    api: TestClient, served_catalog: dict
) -> None:
    token = eval_token(api)
    me = api.get("/api/auth/me", headers=bearer(token)).json()
    assert me["account_type"] == "eval"
    assert me["email"] is None
    assert me["name"] is None

    profile = api.get("/api/profile", headers=bearer(token)).json()
    assert profile["diet"] == "veg"
    assert profile["allergens"] == ["peanut"]
    assert profile["untracked_allergens"] == []
    assert profile["city"] == "Delhi"  # Gurugram is served from Delhi (D-016)
    assert profile["default_budget"] == 500
    assert profile["default_budget_paise"] == 50000
    address = profile["delivery_address"]
    assert address["location_source"] == "city_reference"
    assert (address["lat"], address["lng"]) == served_catalog["Delhi"]


def test_every_request_creates_a_fresh_isolated_user(
    api: TestClient, migrated_engine: Engine
) -> None:
    tokens = [eval_token(api) for _ in range(3)]
    ids = {api.get("/api/auth/me", headers=bearer(t)).json()["id"] for t in tokens}
    assert len(ids) == 3
    with Session(migrated_engine) as session:
        users = session.scalars(select(User).where(User.id.in_([uuid.UUID(i) for i in ids]))).all()
        assert {u.account_type for u in users} == {AccountType.EVAL}
        assert all(u.email is None and u.password_hash is None for u in users)
        # No carts exist yet; when they do, they belong to exactly one user id.
        assert session.scalar(select(func.count()).select_from(Cart)) == 0


@pytest.mark.parametrize("diet", ["veg", "jain", "eggetarian", "nonveg"])
def test_all_four_diets(api: TestClient, diet: str) -> None:
    token = eval_token(api, diet=diet)
    assert api.get("/api/profile", headers=bearer(token)).json()["diet"] == diet


@pytest.mark.parametrize("budget", [None, "omitted"])
def test_budget_may_be_null_or_omitted(api: TestClient, budget: Any) -> None:
    body: dict[str, Any] = {"diet": "jain", "allergens": [], "city": "Mumbai"}
    if budget != "omitted":
        body["budget"] = budget
    response = api.post("/api/eval/token", json=body)
    assert response.status_code == 200
    profile = api.get("/api/profile", headers=bearer(response.json()["token"])).json()
    assert profile["default_budget"] is None


def test_allergens_may_be_omitted_and_unchecked_ones_are_kept(api: TestClient) -> None:
    token = eval_token(api, allergens=["Tree nuts", "milk", "fish"])
    profile = api.get("/api/profile", headers=bearer(token)).json()
    assert profile["allergens"] == ["dairy", "tree_nut"]
    assert profile["untracked_allergens"] == ["fish"]
    response = api.post("/api/eval/token", json={"diet": "veg", "city": "Delhi"})
    assert response.status_code == 200


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("city", "Atlantis"),
        ("city", ""),
        ("city", None),
        ("diet", "vegan"),
        ("diet", "carnivore"),
        ("budget", 0),
        ("budget", -500),
        ("budget", "500"),
        ("budget", True),
        ("budget", 10**9),
        ("budget", 499.999),
        ("allergens", ["unicorn"]),
        ("allergens", "peanuts"),
        ("is_admin", True),
    ],
)
def test_invalid_requests_are_rejected_without_creating_a_user(
    api: TestClient, migrated_engine: Engine, field: str, value: Any
) -> None:
    response = api.post("/api/eval/token", json={**EXAMPLE, field: value})
    assert response.status_code == 422
    assert error_code(response) == "validation_error"
    assert "token" not in response.json()
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0


def test_missing_required_fields_are_rejected(api: TestClient) -> None:
    for missing in ("diet", "city"):
        body = {k: v for k, v in EXAMPLE.items() if k != missing}
        response = api.post("/api/eval/token", json=body)
        assert response.status_code == 422
        assert response.json()["error"]["details"][0]["field"].endswith(missing)


def test_valid_city_without_restaurants_is_rejected(api: TestClient) -> None:
    response = api.post("/api/eval/token", json={**EXAMPLE, "city": "Pune"})
    assert response.status_code == 422
    assert error_code(response) == "city_not_served"


def test_no_login_or_key_is_needed_and_auth_headers_are_ignored(api: TestClient) -> None:
    other = eval_token(api)
    response = api.post("/api/eval/token", json=EXAMPLE, headers=bearer(other))
    assert response.status_code == 200
    # The new token belongs to a NEW user, not to the caller's token.
    first = api.get("/api/auth/me", headers=bearer(other)).json()["id"]
    second = api.get("/api/auth/me", headers=bearer(response.json()["token"])).json()["id"]
    assert first != second


def test_eval_token_lifetime_comes_from_its_own_setting(
    served_catalog: dict, make_settings: Callable[..., Settings]
) -> None:
    settings = make_settings(eval_token_expire_minutes=90)
    with TestClient(create_app(settings)) as client:
        token = eval_token(client)
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["exp"] - claims["iat"] == 90 * 60
    assert claims["acct"] == "eval"


def test_rate_limit_allows_an_evaluation_run_then_answers_429(
    served_catalog: dict, make_settings: Callable[..., Settings]
) -> None:
    settings = make_settings(eval_tokens_per_minute=5)
    with TestClient(create_app(settings), raise_server_exceptions=False) as client:
        codes = [client.post("/api/eval/token", json=EXAMPLE).status_code for _ in range(7)]
        assert codes == [200] * 5 + [429] * 2
        limited = client.post("/api/eval/token", json=EXAMPLE)
        assert error_code(limited) == "rate_limited"
        assert int(limited.headers["Retry-After"]) >= 1


def test_default_limit_is_enough_for_the_official_intents(api: TestClient) -> None:
    # 40 official intents + 40 retries still fit in the default 120/minute.
    codes = {api.post("/api/eval/token", json=EXAMPLE).status_code for _ in range(80)}
    assert codes == {200}


def test_catalogue_not_loaded_is_503(client: TestClient, migrated_engine: Engine) -> None:
    response = client.post("/api/eval/token", json=EXAMPLE)
    assert response.status_code == 503
    assert error_code(response) == "catalog_unavailable"
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(User)) == 0

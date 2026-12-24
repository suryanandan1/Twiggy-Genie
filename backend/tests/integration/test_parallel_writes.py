"""Different users changing different things at the same moment.

Nothing here conflicts, so everybody must succeed. SQLite needs help with that:
a transaction that has read something (the login check reads the user) cannot
start to write once somebody else has written. It fails at once with "database
is locked", which the user would see as a 500. ``begin_change`` prevents it.

Each call runs in its own thread and database session, like a parallel request.
Carts, orders and chat messages have tests of their own (test_*_concurrency.py).
"""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.rate_limit import RateLimiters
from app.models import Cart, Conversation, User
from app.schemas.auth import RegisterRequest
from app.schemas.profile import ProfileUpdate
from app.services import auth_service, cart_service, conversation_service, profile_service
from tests.api_support import GOOD_PASSWORD, bearer, register_token, unique_email
from tests.catalog_support import AT_LUNCH

WORKERS = 8


@pytest.fixture
def user_ids(api: TestClient) -> list[uuid.UUID]:
    tokens = [register_token(api, city="Bengaluru") for _ in range(WORKERS)]
    return [uuid.UUID(api.get("/api/auth/me", headers=bearer(t)).json()["id"]) for t in tokens]


def _together(
    engine: Engine, user_ids: list[uuid.UUID], change: Callable[[Session, User], Any]
) -> None:
    """Every user makes the same kind of change at once. Any failure is raised here."""
    barrier = threading.Barrier(len(user_ids), timeout=20)

    def worker(user_id: uuid.UUID) -> None:
        with Session(engine, expire_on_commit=False) as session:
            user = session.get(User, user_id)  # what the login check reads
            assert user is not None
            barrier.wait()
            change(session, user)

    with ThreadPoolExecutor(max_workers=len(user_ids)) as pool:
        list(pool.map(worker, user_ids))


def test_profiles(migrated_engine: Engine, user_ids: list[uuid.UUID]) -> None:
    changes = ProfileUpdate(name="Asha", allergens=["peanut", "soy"], default_budget=450)

    _together(
        migrated_engine,
        user_ids,
        lambda session, user: profile_service.update_profile(session, user, changes),
    )

    with Session(migrated_engine) as session:
        users = [session.get_one(User, user_id) for user_id in user_ids]
        assert {u.profile.default_budget_paise for u in users if u.profile} == {45_000}
        assert all(len(u.profile.allergens) == 2 for u in users if u.profile)


def test_conversations(migrated_engine: Engine, user_ids: list[uuid.UUID]) -> None:
    def count() -> int | None:
        with Session(migrated_engine) as session:
            return session.scalar(select(func.count()).where(Conversation.user_id.in_(user_ids)))

    _together(migrated_engine, user_ids, conversation_service.create)
    assert count() == WORKERS

    def delete_own(session: Session, user: User) -> None:
        [mine] = conversation_service.list_for_user(session, user, limit=5, offset=0)
        conversation_service.delete(session, user, mine.id)

    _together(migrated_engine, user_ids, delete_own)
    assert count() == 0


def test_first_looks_at_the_cart(
    migrated_engine: Engine, user_ids: list[uuid.UUID], settings: Settings
) -> None:
    """Looking creates the empty cart. Here every new user has two tabs open."""
    half = user_ids[: WORKERS // 2]
    _together(
        migrated_engine,
        half * 2,
        lambda session, user: cart_service.get_cart(session, user, settings, AT_LUNCH),
    )

    with Session(migrated_engine) as session:
        owners = session.scalars(select(Cart.user_id).where(Cart.user_id.in_(half))).all()
        assert sorted(owners) == sorted(half)  # one cart each


def test_logouts(migrated_engine: Engine, user_ids: list[uuid.UUID]) -> None:
    """A logout that failed would leave the token valid."""

    def versions() -> list[int]:
        with Session(migrated_engine) as session:
            return [session.get_one(User, user_id).token_version for user_id in user_ids]

    before = versions()
    _together(migrated_engine, user_ids, auth_service.logout)
    assert versions() == [version + 1 for version in before]


def _sign_up_together(engine: Engine, settings: Settings, emails: list[str]) -> list[str]:
    """Returns "ok" or the error code of each sign-up."""
    limiters = RateLimiters.from_settings(settings)
    barrier = threading.Barrier(len(emails), timeout=20)

    def worker(email: str) -> str:
        request = RegisterRequest(name="Asha", email=email, password=GOOD_PASSWORD)
        with Session(engine, expire_on_commit=False) as session:
            barrier.wait()
            try:
                auth_service.register_user(session, request, settings, limiters, "test")
            except auth_service.EmailTakenError as error:
                return error.code
            return "ok"

    with ThreadPoolExecutor(max_workers=len(emails)) as pool:
        return list(pool.map(worker, emails))


def test_sign_ups_with_different_emails(
    migrated_engine: Engine, api: TestClient, settings: Settings
) -> None:
    emails = [unique_email() for _ in range(WORKERS)]
    assert _sign_up_together(migrated_engine, settings, emails) == ["ok"] * WORKERS


def test_sign_ups_with_the_same_email(
    migrated_engine: Engine, api: TestClient, settings: Settings
) -> None:
    results = _sign_up_together(migrated_engine, settings, [unique_email()] * WORKERS)
    assert sorted(results) == ["email_taken"] * (WORKERS - 1) + ["ok"]

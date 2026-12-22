"""Simultaneous changes to one cart, each in its own thread and database
session, exactly as parallel HTTP requests would run.

The cart row is locked at the start of every change (PostgreSQL: SELECT ...
FOR UPDATE; SQLite: the database write lock), so changes run one after the
other: no lost updates, no budget or single-restaurant rule bypassed by a
race, and the version goes up exactly once per successful change.
"""

import threading
import uuid
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.errors import AppError
from app.models import Cart, IdempotencyRecord, User
from app.schemas.cart import AddCartItemIn, UpdateCartItemIn
from app.services import cart_service
from tests.cart_support import (
    DAL_TADKA,
    JAIN_THALI,
    MASALA_DOSA,
    add,
    item_id,
    lines,
    ok,
    shopper,
    view,
)
from tests.catalog_support import AT_LUNCH

WORKERS = 8


def _user_id(engine: Engine, cart_id: str) -> uuid.UUID:
    with Session(engine) as session:
        cart = session.get(Cart, uuid.UUID(cart_id))
        assert cart is not None
        return cart.user_id


def _user_id_without_cart(client: TestClient, token: str) -> uuid.UUID:
    me = client.get("/api/auth/me", headers={"Authorization": f"Bearer {token}"})
    assert me.status_code == 200, me.text
    return uuid.UUID(me.json()["id"])


def _run_together(
    engine: Engine, user_id: uuid.UUID, calls: list[Callable[[Session, User], Any]]
) -> list[Any]:
    """Run each call in its own thread and session, all released at once.
    Returns each call's result, or the AppError it raised."""
    barrier = threading.Barrier(len(calls))

    def worker(call: Callable[[Session, User], Any]) -> Any:
        with Session(engine, expire_on_commit=False) as session:
            user = session.get(User, user_id)
            assert user is not None
            _ = user.profile  # load what authentication would have loaded
            barrier.wait()
            try:
                return call(session, user)
            except AppError as error:
                return error

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(worker, calls))


def _adder(settings: Settings, dish_id: str, quantity: int = 1, key: str | None = None):
    body = AddCartItemIn(dish_id=dish_id, quantity=quantity)
    return lambda session, user: cart_service.add_item(session, user, body, settings, AT_LUNCH, key)


def _codes(results: list[Any]) -> list[str]:
    return sorted(r.code if isinstance(r, AppError) else "ok" for r in results)


def test_parallel_adds_are_all_counted(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 1))
    user_id = _user_id(migrated_engine, cart["id"])
    results = _run_together(migrated_engine, user_id, [_adder(settings, MASALA_DOSA)] * WORKERS)
    assert _codes(results) == ["ok"] * WORKERS
    final = view(cat, token)
    assert lines(final) == {MASALA_DOSA: 1 + WORKERS}  # no lost update
    assert final["version"] == cart["version"] + WORKERS
    versions = sorted(r.cart.version for r in results)
    assert versions == list(range(cart["version"] + 1, cart["version"] + WORKERS + 1))


def test_parallel_first_adds_create_one_cart(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    user_id = _user_id_without_cart(cat, token)  # no cart exists yet
    results = _run_together(migrated_engine, user_id, [_adder(settings, MASALA_DOSA)] * WORKERS)
    assert _codes(results) == ["ok"] * WORKERS
    with Session(migrated_engine) as session:
        count = session.scalar(
            select(func.count()).select_from(Cart).where(Cart.user_id == user_id)
        )
    assert count == 1
    assert lines(view(cat, token)) == {MASALA_DOSA: WORKERS}


def test_parallel_adds_cannot_mix_restaurants(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    user_id = _user_id(migrated_engine, view(cat, token)["id"])  # empty cart
    calls = [_adder(settings, MASALA_DOSA), _adder(settings, DAL_TADKA)] * (WORKERS // 2)
    results = _run_together(migrated_engine, user_id, calls)
    final = view(cat, token)
    assert len(final["items"]) == 1  # one restaurant won; the other got 409
    winner = final["items"][0]["dish_id"]
    assert final["items"][0]["quantity"] == WORKERS // 2
    assert _codes(results) == sorted(
        ["ok"] * (WORKERS // 2) + ["cart_has_other_restaurant"] * (WORKERS // 2)
    )
    assert final["restaurant"]["id"] == ("R801" if winner == MASALA_DOSA else "R804")


def test_parallel_adds_cannot_overspend_the_budget(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    # Rs 300 pays for 2 dosas (Rs 298 with GST and delivery), not 3 (Rs 424).
    token = shopper(cat, budget=300)
    user_id = _user_id(migrated_engine, view(cat, token)["id"])
    results = _run_together(migrated_engine, user_id, [_adder(settings, MASALA_DOSA)] * 5)
    assert _codes(results) == ["budget_exceeded"] * 3 + ["ok"] * 2
    final = view(cat, token)
    assert lines(final) == {MASALA_DOSA: 2}
    assert final["budget"]["within_budget"] is True


def test_parallel_retries_with_one_key_change_the_cart_once(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    start = view(cat, token)
    user_id = _user_id(migrated_engine, start["id"])
    results = _run_together(
        migrated_engine, user_id, [_adder(settings, MASALA_DOSA, 2, key="same")] * WORKERS
    )
    assert sorted(r.replayed for r in results) == [False] + [True] * (WORKERS - 1)
    assert {r.cart.version for r in results} == {start["version"] + 1}
    final = view(cat, token)
    assert lines(final) == {MASALA_DOSA: 2}
    with Session(migrated_engine) as session:
        assert len(session.scalars(select(IdempotencyRecord)).all()) == 1


def test_parallel_mixed_changes_stay_consistent(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 10))
    cart = ok(add(cat, token, JAIN_THALI, 10))
    user_id = _user_id(migrated_engine, cart["id"])
    dosa, thali = item_id(cart, MASALA_DOSA), item_id(cart, JAIN_THALI)

    def update(line: int, delta: int) -> Callable[[Session, User], Any]:
        body = UpdateCartItemIn(delta=delta)
        return lambda s, u: cart_service.update_item(s, u, line, body, settings, AT_LUNCH)

    calls = [update(dosa, -1)] * 4 + [update(thali, 2)] * 3 + [_adder(settings, MASALA_DOSA, 3)]
    results = _run_together(migrated_engine, user_id, calls)
    assert _codes(results) == ["ok"] * len(calls)
    final = view(cat, token)
    assert lines(final) == {MASALA_DOSA: 10 - 4 + 3, JAIN_THALI: 10 + 6}
    assert final["version"] == cart["version"] + len(calls)

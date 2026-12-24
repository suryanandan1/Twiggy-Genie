"""Simultaneous order requests, each in its own thread and database session,
exactly as parallel HTTP requests would run (see test_cart_concurrency.py).

- Many checkouts with ONE confirmation: exactly one order.
- A checkout racing a cart change: never an order with contents that were
  not previewed.
- Many readers tracking one order: every status recorded exactly once.
- Parallel previews: exactly one confirmation stays usable.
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
from app.models import Order, OrderConfirmation, OrderStatusEvent, User
from app.schemas.cart import AddCartItemIn
from app.schemas.order import CancelOrderIn, PlaceOrderIn, PreviewOrderIn
from app.services import cart_service, order_service
from tests.api_support import bearer
from tests.cart_support import JAIN_THALI, MASALA_DOSA, add, ok, shopper
from tests.catalog_support import AT_LUNCH
from tests.order_support import minutes, previewed

WORKERS = 8


def _user_id(client: TestClient, token: str) -> uuid.UUID:
    me = client.get("/api/auth/me", headers=bearer(token))
    assert me.status_code == 200, me.text
    return uuid.UUID(me.json()["id"])


def _run_together(
    engine: Engine, user_id: uuid.UUID, calls: list[Callable[[Session, User], Any]]
) -> list[Any]:
    """Each call in its own thread and session, all released at once.
    Returns each call's result, or the AppError it raised."""
    barrier = threading.Barrier(len(calls))

    def worker(call: Callable[[Session, User], Any]) -> Any:
        with Session(engine, expire_on_commit=False) as session:
            user = session.get(User, user_id)
            assert user is not None
            _ = user.profile
            barrier.wait()
            try:
                return call(session, user)
            except AppError as error:
                return error

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        return list(pool.map(worker, calls))


def _codes(results: list[Any]) -> list[str]:
    return sorted(r.code if isinstance(r, AppError) else "ok" for r in results)


def _count(engine: Engine, model: type, *where: Any) -> int:
    with Session(engine) as session:
        return session.scalar(select(func.count()).select_from(model).where(*where)) or 0


def test_parallel_checkouts_with_one_confirmation_place_one_order(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    body = PlaceOrderIn(confirmation_id=previewed(cat, token)["confirmation_id"])
    user_id = _user_id(cat, token)

    def placer(session: Session, user: User) -> Any:
        return order_service.place_order(session, user, body, settings, AT_LUNCH)

    results = _run_together(migrated_engine, user_id, [placer] * WORKERS)
    codes = _codes(results)
    assert codes.count("ok") == 1, codes
    # The losers waited for the lock, then found the confirmation used (or
    # the cart already checked out, which invalidates nothing more).
    assert set(codes) - {"ok"} <= {"confirmation_already_used"}, codes
    assert _count(migrated_engine, Order, Order.user_id == user_id) == 1
    assert (
        _count(migrated_engine, OrderConfirmation, OrderConfirmation.consumed_at.is_not(None)) == 1
    )


def test_parallel_checkouts_with_one_key_return_the_same_order(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    body = PlaceOrderIn(confirmation_id=previewed(cat, token)["confirmation_id"])
    user_id = _user_id(cat, token)

    def placer(session: Session, user: User) -> Any:
        return order_service.place_order(session, user, body, settings, AT_LUNCH, "same-key")

    results = _run_together(migrated_engine, user_id, [placer] * WORKERS)
    assert _codes(results) == ["ok"] * WORKERS
    assert len({r.order.reference for r in results}) == 1
    assert sum(not r.replayed for r in results) == 1
    assert _count(migrated_engine, Order, Order.user_id == user_id) == 1


def test_a_checkout_racing_a_cart_change_never_orders_unpreviewed_food(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    for _round in range(3):
        token = shopper(cat)
        ok(add(cat, token, MASALA_DOSA, 2))
        body = PlaceOrderIn(confirmation_id=previewed(cat, token)["confirmation_id"])
        user_id = _user_id(cat, token)
        extra = AddCartItemIn(dish_id=JAIN_THALI, quantity=1)

        def placer(session: Session, user: User, body: PlaceOrderIn = body) -> Any:
            return order_service.place_order(session, user, body, settings, AT_LUNCH)

        def changer(session: Session, user: User, extra: AddCartItemIn = extra) -> Any:
            return cart_service.add_item(session, user, extra, settings, AT_LUNCH)

        place_result, change_result = _run_together(migrated_engine, user_id, [placer, changer])
        assert not isinstance(change_result, AppError)  # a cart change always succeeds
        if isinstance(place_result, AppError):
            # The change won: the preview no longer matches the cart.
            assert place_result.code == "confirmation_invalidated"
            assert _count(migrated_engine, Order, Order.user_id == user_id) == 0
        else:
            # The checkout won: the order holds exactly what was previewed,
            # and the thali went into the NEXT cart.
            assert [(i.dish_id, i.quantity) for i in place_result.order.items] == [(MASALA_DOSA, 2)]
            assert [(i.dish_id, i.quantity) for i in change_result.cart.items] == [(JAIN_THALI, 1)]


def test_parallel_readers_record_each_status_once(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    order = cat.post(
        "/api/orders", json={"confirmation_id": confirmation_id}, headers=bearer(token)
    ).json()
    assert order["status"] == "placed"
    user_id = _user_id(cat, token)
    later = AT_LUNCH + minutes(30)  # all four remaining steps are due

    def reader(session: Session, user: User) -> Any:
        return order_service.get_order(session, user, order["reference"], later)

    results = _run_together(migrated_engine, user_id, [reader] * WORKERS)
    assert _codes(results) == ["ok"] * WORKERS
    assert {r.status.value for r in results} == {"delivered"}
    with Session(migrated_engine) as session:
        stored = session.scalars(select(Order).where(Order.reference == order["reference"])).one()
        events = session.scalars(
            select(OrderStatusEvent.status).where(OrderStatusEvent.order_id == stored.id)
        ).all()
    assert sorted(e.value for e in events) == sorted(
        ["placed", "accepted", "preparing", "out_for_delivery", "delivered"]
    )


def test_parallel_cancel_and_track_agree(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    reference = cat.post(
        "/api/orders", json={"confirmation_id": confirmation_id}, headers=bearer(token)
    ).json()["reference"]
    user_id = _user_id(cat, token)
    moment = AT_LUNCH + minutes(1.5)

    def canceller(session: Session, user: User) -> Any:
        return order_service.cancel_order(
            session, user, reference, CancelOrderIn(), settings, moment
        )

    def reader(session: Session, user: User) -> Any:
        return order_service.get_order(session, user, reference, moment)

    results = _run_together(migrated_engine, user_id, [canceller] * 4 + [reader] * 4)
    codes = _codes(results)
    assert codes.count("ok") == 5, codes  # one cancel + four reads
    assert codes.count("order_already_cancelled") == 3, codes
    with Session(migrated_engine, expire_on_commit=False) as session:
        user = session.get(User, user_id)
        assert user is not None
        final = order_service.get_order(session, user, reference, AT_LUNCH + minutes(60))
    assert [e.status.value for e in final.timeline] == ["placed", "accepted", "cancelled"]


def test_parallel_previews_leave_one_usable_confirmation(
    cat: TestClient, migrated_engine: Engine, settings: Settings
) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    user_id = _user_id(cat, token)

    def previewer(session: Session, user: User) -> Any:
        return order_service.preview_order(session, user, PreviewOrderIn(), settings, AT_LUNCH)

    results = _run_together(migrated_engine, user_id, [previewer] * WORKERS)
    assert _codes(results) == ["ok"] * WORKERS
    open_rows = _count(
        migrated_engine,
        OrderConfirmation,
        OrderConfirmation.user_id == user_id,
        OrderConfirmation.invalidated_at.is_(None),
        OrderConfirmation.consumed_at.is_(None),
    )
    assert open_rows == 1
    usable = 0
    for result in results:
        response = cat.post(
            "/api/orders", json={"confirmation_id": result.confirmation_id}, headers=bearer(token)
        )
        usable += response.status_code == 201
    assert usable == 1

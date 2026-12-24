"""Cart side effects: confirmations invalidated, idempotent retries, and
changes really stored in the database."""

import hashlib
import uuid
from datetime import datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.models import Cart, CartItem, IdempotencyRecord, OrderConfirmation
from app.models.enums import CartStatus, ConfirmationStage
from app.utils.time import utc_now
from tests.api_support import bearer, error_code
from tests.cart_support import (
    DAL_TADKA,
    JAIN_THALI,
    MASALA_DOSA,
    PEANUT_DOSA,
    add,
    clear,
    item_id,
    lines,
    ok,
    patch,
    remove,
    shopper,
    view,
)

# --- confirmations ---------------------------------------------------------------


def _confirmation(
    engine: Engine, cart: dict, *, consumed: bool = False, created: datetime | None = None
) -> uuid.UUID:
    with Session(engine) as session:
        row = session.get(Cart, uuid.UUID(cart["id"]))
        assert row is not None
        # ONE clock reading for every timestamp. Left to their defaults,
        # created_at/updated_at would be read at flush time, a few
        # microseconds AFTER ``now`` on a high-resolution clock (Linux, CI),
        # so consumed_at = now < created_at would break the database rule
        # "consumed_at >= created_at". (Windows' coarser clock hid it.)
        now = created or utc_now()
        confirmation = OrderConfirmation(
            token_digest=hashlib.sha256(uuid.uuid4().bytes).hexdigest(),
            user_id=row.user_id,
            cart_id=row.id,
            cart_version=cart["version"],
            cart_fingerprint="0" * 64,
            total_paise=cart["pricing"]["total_paise"],
            stage=ConfirmationStage.STANDARD,
            created_at=now,
            updated_at=now,
            expires_at=now + timedelta(minutes=10),
            consumed_at=now if consumed else None,
        )
        session.add(confirmation)
        session.commit()
        return confirmation.id


def _invalidated(engine: Engine, confirmation_id: uuid.UUID) -> bool:
    with Session(engine) as session:
        row = session.get(OrderConfirmation, confirmation_id)
        assert row is not None
        return row.invalidated_at is not None


def test_every_mutation_invalidates_open_confirmations(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    line = item_id(cart, MASALA_DOSA)
    mutations = [
        lambda: add(cat, token, MASALA_DOSA),
        lambda: patch(cat, token, line, quantity=1),
        lambda: patch(cat, token, line, delta=1),
        lambda: patch(cat, token, line, dish_id=JAIN_THALI),
        lambda: add(cat, token, MASALA_DOSA),
        lambda: remove(cat, token, item_id(view(cat, token), MASALA_DOSA)),
        lambda: clear(cat, token),
    ]
    for mutate in mutations:
        current = view(cat, token)
        if not current["items"]:
            current = ok(add(cat, token, MASALA_DOSA))
        confirmation = _confirmation(migrated_engine, current)
        assert not _invalidated(migrated_engine, confirmation)
        ok(mutate())
        assert _invalidated(migrated_engine, confirmation)


def test_refused_mutation_keeps_the_confirmation(cat: TestClient, migrated_engine: Engine) -> None:
    token = shopper(cat, allergens=["peanuts"])
    cart = ok(add(cat, token, MASALA_DOSA))
    confirmation = _confirmation(migrated_engine, cart)
    assert error_code(add(cat, token, PEANUT_DOSA)) == "allergen_not_allowed"
    assert error_code(add(cat, token, DAL_TADKA)) == "cart_has_other_restaurant"
    view(cat, token)  # reading changes nothing either
    assert not _invalidated(migrated_engine, confirmation)


def test_consumed_and_other_users_confirmations_are_untouched(
    cat: TestClient, migrated_engine: Engine
) -> None:
    mine, theirs = shopper(cat), shopper(cat)
    my_cart = ok(add(cat, mine, MASALA_DOSA))
    their_cart = ok(add(cat, theirs, MASALA_DOSA))
    consumed = _confirmation(migrated_engine, my_cart, consumed=True)
    other = _confirmation(migrated_engine, their_cart)
    ok(add(cat, mine, MASALA_DOSA))
    with Session(migrated_engine) as session:
        row = session.get(OrderConfirmation, consumed)
        assert row is not None and row.invalidated_at is None  # an order already used it
    assert not _invalidated(migrated_engine, other)


def test_confirmation_from_a_clock_ahead_is_still_invalidated(
    cat: TestClient, migrated_engine: Engine
) -> None:
    """Regression (Phase 6A): a confirmation whose created_at is later than
    the cart change's clock reading (clock stepped back, or a worker whose
    clock runs ahead) made every cart change fail with a 500: the database
    refused invalidated_at < created_at. Now invalidated_at = created_at."""
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA))
    ahead = _confirmation(migrated_engine, cart, created=utc_now() + timedelta(seconds=30))
    normal = _confirmation(migrated_engine, cart)
    changed = ok(add(cat, token, MASALA_DOSA))
    assert changed["version"] == cart["version"] + 1
    with Session(migrated_engine) as session:
        future = session.get(OrderConfirmation, ahead)
        past = session.get(OrderConfirmation, normal)
        assert future is not None and past is not None
        assert future.invalidated_at == future.created_at  # never before creation
        assert past.invalidated_at is not None
        assert past.created_at <= past.invalidated_at < future.created_at


# --- idempotency ------------------------------------------------------------------


def test_retry_with_the_same_key_changes_the_cart_once(cat: TestClient) -> None:
    token = shopper(cat)
    first = add(cat, token, MASALA_DOSA, 2, key="add-dosa-1")
    assert first.status_code == 200
    assert "Idempotency-Replayed" not in first.headers
    again = add(cat, token, MASALA_DOSA, 2, key="add-dosa-1")
    assert again.status_code == 200
    assert again.headers["Idempotency-Replayed"] == "true"
    assert again.json() == first.json()
    cart = view(cat, token)
    assert lines(cart) == {MASALA_DOSA: 2}  # not 4
    assert cart["version"] == first.json()["version"]


def test_every_mutation_supports_keys(cat: TestClient) -> None:
    token = shopper(cat)
    line = item_id(ok(add(cat, token, MASALA_DOSA, 2)), MASALA_DOSA)
    for call in (
        lambda: patch(cat, token, line, key="k-delta", delta=1),
        lambda: remove(cat, token, line, key="k-remove"),
        lambda: clear(cat, token, key="k-clear"),
    ):
        first, second = call(), call()
        assert (first.status_code, second.status_code) == (200, 200), second.text
        assert second.headers["Idempotency-Replayed"] == "true"
        assert second.json()["version"] == first.json()["version"]


def test_reusing_a_key_for_another_request_is_refused(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2, key="k1"))
    for response in (
        add(cat, token, MASALA_DOSA, 3, key="k1"),  # another quantity
        add(cat, token, JAIN_THALI, 2, key="k1"),  # another dish
        clear(cat, token, key="k1"),  # another operation
    ):
        assert response.status_code == 422
        assert error_code(response) == "idempotency_key_reused"
    assert lines(view(cat, token)) == {MASALA_DOSA: 2}


def test_keys_belong_to_one_user(cat: TestClient) -> None:
    alice, bob = shopper(cat), shopper(cat)
    ok(add(cat, alice, MASALA_DOSA, 2, key="same-key"))
    response = add(cat, bob, MASALA_DOSA, 2, key="same-key")
    assert response.status_code == 200
    assert "Idempotency-Replayed" not in response.headers  # Bob's own new request
    assert response.json()["id"] != view(cat, alice)["id"]


def test_refused_requests_are_not_remembered(cat: TestClient, migrated_engine: Engine) -> None:
    token = shopper(cat, budget=200)
    response = add(cat, token, MASALA_DOSA, 2, key="retry-me")
    assert error_code(response) == "budget_exceeded"
    with Session(migrated_engine) as session:
        assert session.scalars(select(IdempotencyRecord)).all() == []
    assert (
        cat.patch("/api/profile", json={"default_budget": 400}, headers=bearer(token)).status_code
        == 200
    )
    response = add(cat, token, MASALA_DOSA, 2, key="retry-me")  # now it runs
    assert response.status_code == 200
    assert "Idempotency-Replayed" not in response.headers


def test_expired_keys_run_again(cat: TestClient, migrated_engine: Engine) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 1, key="old"))
    with Session(migrated_engine) as session:
        record = session.scalars(select(IdempotencyRecord)).one()
        session.execute(
            update(IdempotencyRecord)
            .where(IdempotencyRecord.id == record.id)
            .values(
                created_at=record.created_at - timedelta(hours=48),
                expires_at=record.created_at - timedelta(hours=24),
            )
        )
        session.commit()
    response = add(cat, token, MASALA_DOSA, 1, key="old")
    assert response.status_code == 200
    assert "Idempotency-Replayed" not in response.headers
    assert lines(response.json()) == {MASALA_DOSA: 2}
    with Session(migrated_engine) as session:
        assert len(session.scalars(select(IdempotencyRecord)).all()) == 1  # replaced


def test_invalid_keys_are_refused(cat: TestClient) -> None:
    token = shopper(cat)
    for key in ("has space", "a" * 101, "semi;colon"):
        response = add(cat, token, MASALA_DOSA, key=key)
        assert response.status_code == 422, key
        assert error_code(response) in {"invalid_idempotency_key", "validation_error"}
    assert view(cat, token)["items"] == []


def test_cors_allows_the_idempotency_headers(cat: TestClient) -> None:
    preflight = cat.options(
        "/api/cart/items",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "authorization,content-type,idempotency-key",
        },
    )
    assert preflight.status_code == 200
    assert "idempotency-key" in preflight.headers["access-control-allow-headers"].lower()
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, key="cors"))
    replay = cat.post(
        "/api/cart/items",
        json={"dish_id": MASALA_DOSA, "quantity": 1},
        headers={**bearer(token), "Idempotency-Key": "cors", "Origin": "http://localhost:5173"},
    )
    exposed = replay.headers["access-control-expose-headers"].lower()
    assert "idempotency-replayed" in exposed


# --- persistence ------------------------------------------------------------------


def test_changes_are_stored_in_the_database(cat: TestClient, migrated_engine: Engine) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    cart = ok(add(cat, token, JAIN_THALI, 1))
    with Session(migrated_engine) as session:
        row = session.get(Cart, uuid.UUID(cart["id"]))
        assert row is not None
        assert (row.status, row.restaurant_id, row.version) == (
            CartStatus.ACTIVE,
            "R801",
            cart["version"],
        )
        stored = {i.dish_id: i.quantity for i in session.scalars(
            select(CartItem).where(CartItem.cart_id == row.id)
        )}  # fmt: skip
        assert stored == {MASALA_DOSA: 2, JAIN_THALI: 1}
        assert all(i.added_by_user_id == row.user_id for i in row.items)
    ok(clear(cat, token))
    with Session(migrated_engine) as session:
        row = session.get(Cart, uuid.UUID(cart["id"]))
        assert row is not None and row.restaurant_id is None
        assert session.scalars(select(CartItem).where(CartItem.cart_id == row.id)).all() == []


def test_one_active_cart_per_user(cat: TestClient, migrated_engine: Engine) -> None:
    token = shopper(cat)
    ids = {view(cat, token)["id"], ok(add(cat, token, MASALA_DOSA))["id"],
           ok(clear(cat, token))["id"]}  # fmt: skip
    assert len(ids) == 1
    with Session(migrated_engine) as session:
        assert len(session.scalars(select(Cart)).all()) == 1


def test_version_moves_even_within_one_clock_tick(
    cat: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Regression: the version used to follow updated_at, so two changes in
    # the same clock tick (seen with 8 parallel requests) counted as one.
    from app.services import cart_service

    frozen = utc_now()
    monkeypatch.setattr(cart_service, "utc_now", lambda: frozen)
    token = shopper(cat)
    start = ok(add(cat, token, MASALA_DOSA))["version"]
    line = item_id(view(cat, token), MASALA_DOSA)
    assert ok(patch(cat, token, line, delta=1))["version"] == start + 1
    assert ok(patch(cat, token, line, delta=-1))["version"] == start + 2
    assert ok(add(cat, token, MASALA_DOSA))["version"] == start + 3

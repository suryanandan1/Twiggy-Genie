"""Order endpoints (Phase 6B): preview, place, history, tracking with the
simulated lifecycle, cancellation, the ₹2,000 second confirmation and the
explicit budget authorization (official intent 5's conflict, D-053).

Catalogue facts (tests/cart_support.py): two masala dosas from R801 cost
₹298.00 (food 240 + GST 12 + delivery 46), prep 12 min, travel 16 min.
Express thali x 5 = food 2,000 + GST 100 + delivery 46 = ₹2,146.00.
"""

import hashlib
import uuid
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select, update
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.models import Cart, Dish, Order, OrderConfirmation, OrderStatusEvent
from app.models.enums import CartStatus, ConfirmationStage
from tests.api_support import bearer, error_code
from tests.cart_support import (
    EXPRESS_THALI,
    JAIN_THALI,
    MASALA_DOSA,
    add,
    clear,
    item_id,
    lines,
    ok,
    patch,
    shopper,
    view,
)
from tests.catalog_support import AT_LUNCH, ist
from tests.order_support import (
    TWO_DOSAS_TOTAL,
    authorize,
    cancel,
    confirm_high_value,
    history,
    minutes,
    place,
    placed,
    preview,
    previewed,
    statuses,
    track,
    tracked,
)

SetNow = Callable[[Any], None]
HIGH_VALUE_TOTAL = 2146.0


def _ordered(client: TestClient, token: str, dish: str = MASALA_DOSA, qty: int = 2) -> dict:
    ok(add(client, token, dish, qty))
    return placed(client, token, previewed(client, token)["confirmation_id"])


def _events(engine: Engine, reference: str) -> list[tuple[str, Any]]:
    with Session(engine) as session:
        order = session.scalars(select(Order).where(Order.reference == reference)).one()
        rows = session.scalars(
            select(OrderStatusEvent)
            .where(OrderStatusEvent.order_id == order.id)
            .order_by(OrderStatusEvent.id)
        ).all()
        return [(row.status.value, row.occurred_at) for row in rows]


# --- preview ----------------------------------------------------------------------------


def test_preview_returns_the_checked_order_and_a_confirmation_id(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    body = previewed(cat, token)

    assert body["confirmation_id"].startswith("tgc_")
    assert len(body["confirmation_id"]) == 47
    assert body["stage"] == "standard"
    assert body["requires_high_value_confirmation"] is False
    assert body["expires_at"] == "2026-12-22T13:05:00+05:30"  # 300 s, in IST
    assert body["expires_in_seconds"] == 300
    assert body["cart"]["id"] == cart["id"]
    assert body["cart"]["version"] == cart["version"]
    assert body["cart"]["pricing"]["total"] == TWO_DOSAS_TOTAL
    assert body["cart"]["eta"]["eta_minutes"] == 28
    assert body["cart"]["ready_for_checkout"] is True
    assert body["delivery_address"] == {
        "text": "Bengaluru (no street address given)",
        "city": "Bengaluru",
        "location_source": "city_reference",
    }
    assert body["spending_limit"] == {
        "budget": None, "budget_source": None, "request_max_total": None,
        "effective_limit": None, "within_limit": True,
    }  # fmt: skip
    assert "Only if they confirm" in body["next_step"]


def test_only_the_digest_of_the_confirmation_id_is_stored(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    with Session(migrated_engine) as session:
        row = session.scalars(select(OrderConfirmation)).one()
        assert row.token_digest == hashlib.sha256(confirmation_id.encode()).hexdigest()
        assert row.total_paise == 29_800
        assert row.stage is ConfirmationStage.STANDARD
        assert set(row.section_digests) == {"cart", "prices", "menu", "profile", "address"}
        stored = " ".join(str(getattr(row, c.key)) for c in OrderConfirmation.__table__.columns)
        assert confirmation_id not in stored
        assert confirmation_id[4:] not in stored


def test_the_preview_body_is_optional(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    response = cat.post("/api/orders/preview", headers=bearer(token))  # no body at all
    assert response.status_code == 201, response.text
    assert response.json()["spending_limit"]["request_max_total"] is None


def test_preview_of_an_empty_cart_is_refused(cat: TestClient) -> None:
    token = shopper(cat)
    response = preview(cat, token)
    assert (response.status_code, error_code(response)) == (422, "cart_empty")
    view(cat, token)  # an empty cart exists now
    assert error_code(preview(cat, token)) == "cart_empty"


def test_preview_reruns_every_cart_rule(cat: TestClient, set_now: SetNow) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    set_now(ist(23, 30))  # R801 closes at 23:00
    response = preview(cat, token)
    assert (response.status_code, error_code(response)) == (409, "restaurant_closed")
    set_now(AT_LUNCH)
    assert (
        cat.patch("/api/profile", json={"diet": "jain"}, headers=bearer(token)).status_code == 200
    )
    response = preview(cat, token)
    assert (response.status_code, error_code(response)) == (422, "diet_not_allowed")
    assert response.json()["error"]["details"][0]["type"] == "diet_not_allowed"


def test_preview_refuses_a_cart_over_the_budget(cat: TestClient) -> None:
    token = shopper(cat, budget=300)
    ok(add(cat, token, MASALA_DOSA, 2))  # 298
    assert (
        cat.patch("/api/profile", json={"default_budget": 250}, headers=bearer(token)).status_code
        == 200
    )
    response = preview(cat, token)
    assert (response.status_code, error_code(response)) == (422, "budget_exceeded")


def test_a_request_limit_can_only_tighten(cat: TestClient) -> None:
    token = shopper(cat, budget=500)
    ok(add(cat, token, MASALA_DOSA, 2))  # 298
    response = preview(cat, token, max_total=297.99)
    assert (response.status_code, error_code(response)) == (422, "request_limit_exceeded")
    assert "never raised automatically" in response.json()["error"]["message"]
    body = previewed(cat, token, max_total=298)
    assert body["spending_limit"] == {
        "budget": 500.0, "budget_source": "profile_default_budget", "request_max_total": 298.0,
        "effective_limit": 298.0, "within_limit": True,
    }  # fmt: skip
    # A request limit ABOVE the budget does not raise the budget.
    body = previewed(cat, token, max_total=5000)
    assert body["spending_limit"]["effective_limit"] == 500.0


# --- placing ----------------------------------------------------------------------------


def test_placing_creates_an_immutable_snapshot_and_checks_the_cart_out(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, MASALA_DOSA, 2))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    response = place(cat, token, confirmation_id)
    assert response.status_code == 201, response.text
    order = response.json()

    assert order["reference"].startswith("TG-") and len(order["reference"]) == 11
    assert order["status"] == "placed"
    assert order["restaurant"] == {"id": "R801", "name": "Spice Route"}
    assert order["items"] == [
        {
            "line_number": 1, "dish_id": MASALA_DOSA, "name": "Masala Dosa",
            "unit_price": 120.0, "unit_price_paise": 12_000, "quantity": 2,
            "line_total": 240.0, "line_total_paise": 24_000, "veg_type": "veg",
            "jain_friendly": False, "allergen_status": "declared", "allergens": ["dairy"],
        }
    ]  # fmt: skip
    assert order["pricing"] == {
        "currency": "INR", "subtotal": 240.0, "subtotal_paise": 24_000, "taxes": 12.0,
        "taxes_paise": 1_200, "delivery_fee": 46.0, "delivery_fee_paise": 4_600,
        "total": 298.0, "total_paise": 29_800,
    }  # fmt: skip
    assert order["is_high_value"] is False
    assert order["delivery"]["estimated_delivery_at"] == "2026-12-22T13:28:00+05:30"
    assert (order["delivery"]["prep_minutes"], order["delivery"]["travel_minutes"]) == (12, 16)
    assert order["placed_at"] == "2026-12-22T13:00:00+05:30"
    assert statuses(order) == ["placed"]
    assert order["can_cancel"] is True
    assert order["cancellable_until"] == "2026-12-22T13:02:00+05:30"
    assert order["next_status"] == {
        "status": "accepted", "label": "Accepted by the restaurant",
        "expected_at": "2026-12-22T13:01:00+05:30",
    }  # fmt: skip

    # The cart is checked out; the next cart request starts a new, empty cart.
    after = view(cat, token)
    assert after["id"] != cart["id"] and after["items"] == []
    with Session(migrated_engine) as session:
        old = session.get(Cart, uuid.UUID(cart["id"]))
        assert old is not None and old.status is CartStatus.CHECKED_OUT
        confirmation = session.scalars(select(OrderConfirmation)).one()
        assert confirmation.consumed_at is not None

    # Later menu changes never alter the order.
    with Session(migrated_engine) as session:
        session.execute(update(Dish).where(Dish.id == MASALA_DOSA).values(price_paise=99_900))
        session.commit()
    try:
        again = tracked(cat, token, order["reference"])
        assert again["items"] == order["items"] and again["pricing"] == order["pricing"]
    finally:
        with Session(migrated_engine) as session:
            session.execute(update(Dish).where(Dish.id == MASALA_DOSA).values(price_paise=12_000))
            session.commit()


def test_order_items_keep_the_cart_order_and_quantities(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, JAIN_THALI, 1))
    ok(add(cat, token, MASALA_DOSA, 3))
    order = placed(cat, token, previewed(cat, token)["confirmation_id"])
    assert [(i["line_number"], i["dish_id"], i["quantity"]) for i in order["items"]] == [
        (1, JAIN_THALI, 1), (2, MASALA_DOSA, 3),
    ]  # fmt: skip
    assert order["item_count"] == 4


def test_place_is_idempotent_with_a_key(cat: TestClient, migrated_engine: Engine) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    first = place(cat, token, confirmation_id, key="place-1")
    second = place(cat, token, confirmation_id, key="place-1")
    assert (first.status_code, second.status_code) == (201, 201)
    assert second.headers.get("Idempotency-Replayed") == "true"
    assert second.json()["reference"] == first.json()["reference"]
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 1
    # Without the key, a second attempt is refused, never a second order.
    response = place(cat, token, confirmation_id)
    assert (response.status_code, error_code(response)) == (409, "confirmation_already_used")
    assert first.json()["reference"] in response.json()["error"]["message"]


# --- history and tracking ------------------------------------------------------------------


def test_history_lists_only_my_orders_newest_first(cat: TestClient, set_now: SetNow) -> None:
    token, other = shopper(cat), shopper(cat)
    first = _ordered(cat, token)
    set_now(ist(13, 10))
    second = _ordered(cat, token, JAIN_THALI, 1)
    _ordered(cat, other)

    body = history(cat, token)
    assert [o["reference"] for o in body["orders"]] == [second["reference"], first["reference"]]
    assert body["next_offset"] is None
    assert body["orders"][1]["total"] == TWO_DOSAS_TOTAL
    page = history(cat, token, limit=1)
    assert ([o["reference"] for o in page["orders"]], page["next_offset"]) == (
        [second["reference"]], 1,
    )  # fmt: skip
    page = history(cat, token, limit=1, offset=1)
    assert ([o["reference"] for o in page["orders"]], page["next_offset"]) == (
        [first["reference"]], None,
    )  # fmt: skip
    assert history(cat, shopper(cat)) == {"orders": [], "next_offset": None}


def test_history_brings_statuses_up_to_date(cat: TestClient, set_now: SetNow) -> None:
    token = shopper(cat)
    order = _ordered(cat, token)
    set_now(ist(13, 5))
    assert history(cat, token)["orders"][0]["status"] == "preparing"
    assert statuses(tracked(cat, token, order["reference"])) == ["placed", "accepted", "preparing"]


def test_tracking_follows_the_deterministic_lifecycle(
    cat: TestClient, set_now: SetNow, migrated_engine: Engine
) -> None:
    token = shopper(cat)
    reference = _ordered(cat, token)["reference"]
    expected = [
        (AT_LUNCH + minutes(0.5), "placed"),
        (AT_LUNCH + minutes(1), "accepted"),
        (AT_LUNCH + minutes(1.5), "accepted"),
        (AT_LUNCH + minutes(2), "preparing"),
        (AT_LUNCH + minutes(11), "preparing"),
        (AT_LUNCH + minutes(12), "out_for_delivery"),
        (AT_LUNCH + minutes(27), "out_for_delivery"),
        (AT_LUNCH + minutes(28), "delivered"),
    ]
    for moment, status in expected:
        set_now(moment)
        assert tracked(cat, token, reference)["status"] == status, moment

    order = tracked(cat, token, reference)
    assert statuses(order) == ["placed", "accepted", "preparing", "out_for_delivery", "delivered"]
    assert [e["occurred_at"] for e in order["timeline"]] == [
        "2026-12-22T13:00:00+05:30", "2026-12-22T13:01:00+05:30", "2026-12-22T13:02:00+05:30",
        "2026-12-22T13:12:00+05:30", "2026-12-22T13:28:00+05:30",
    ]  # fmt: skip
    assert [e["source"] for e in order["timeline"]] == ["system"] + ["simulation"] * 4
    assert order["delivered_at"] == "2026-12-22T13:28:00+05:30"
    assert order["is_terminal"] is True and order["next_status"] is None
    assert order["can_cancel"] is False

    # Reading again (even much later) records nothing new: each step once.
    set_now(ist(13, 0, day=23))
    tracked(cat, token, reference)
    assert len(_events(migrated_engine, reference)) == 5


def test_a_late_first_read_records_every_step_with_its_scheduled_time(
    cat: TestClient, set_now: SetNow, migrated_engine: Engine
) -> None:
    token = shopper(cat)
    reference = _ordered(cat, token)["reference"]
    set_now(ist(18, 0))  # nobody looked for five hours
    order = tracked(cat, token, reference)
    assert order["status"] == "delivered"
    events = _events(migrated_engine, reference)
    assert [status for status, _ in events] == [
        "placed", "accepted", "preparing", "out_for_delivery", "delivered",
    ]  # fmt: skip
    assert [moment for _, moment in events] == [
        AT_LUNCH, AT_LUNCH + minutes(1), AT_LUNCH + minutes(2), AT_LUNCH + minutes(12),
        AT_LUNCH + minutes(28),
    ]  # fmt: skip


def test_a_reference_is_case_insensitive_and_unknown_ones_are_not_found(cat: TestClient) -> None:
    token = shopper(cat)
    reference = _ordered(cat, token)["reference"]
    assert tracked(cat, token, reference.lower())["reference"] == reference
    for bad in ("TG-00000000", "TG-0000000", "nope", "TG-IIIIIIII", "%20"):
        response = track(cat, token, bad)
        assert (response.status_code, error_code(response)) == (404, "order_not_found"), bad


# --- cancellation ---------------------------------------------------------------------------


def test_cancel_while_placed(cat: TestClient, set_now: SetNow) -> None:
    token = shopper(cat)
    reference = _ordered(cat, token)["reference"]
    set_now(AT_LUNCH + minutes(0.5))
    response = cancel(cat, token, reference, reason="Ordered by mistake")
    assert response.status_code == 200, response.text
    order = response.json()
    assert order["status"] == "cancelled" and order["is_terminal"] is True
    assert order["cancellation_reason"] == "Ordered by mistake"
    assert order["cancelled_at"] == "2026-12-22T13:00:30+05:30"
    assert statuses(order) == ["placed", "cancelled"]
    assert order["timeline"][-1]["source"] == "user"
    assert (order["can_cancel"], order["next_status"]) == (False, None)


def test_cancel_while_accepted_records_the_acceptance_first(
    cat: TestClient, set_now: SetNow
) -> None:
    token = shopper(cat)
    reference = _ordered(cat, token)["reference"]
    set_now(AT_LUNCH + minutes(1.5))  # accepted at 13:01, nobody has read it yet
    order = ok(cancel(cat, token, reference))
    assert statuses(order) == ["placed", "accepted", "cancelled"]
    assert order["cancellation_reason"] is None


def test_no_cancellation_once_the_kitchen_starts(cat: TestClient, set_now: SetNow) -> None:
    token = shopper(cat)
    reference = _ordered(cat, token)["reference"]
    set_now(AT_LUNCH + minutes(2))
    response = cancel(cat, token, reference)
    assert (response.status_code, error_code(response)) == (409, "order_not_cancellable")
    assert "13:02 IST" in response.json()["error"]["message"]
    # The refusal changed nothing, but the steps that became due are recorded.
    assert statuses(tracked(cat, token, reference)) == ["placed", "accepted", "preparing"]


def test_terminal_orders_cannot_change_again(cat: TestClient, set_now: SetNow) -> None:
    token = shopper(cat)
    delivered = _ordered(cat, token)["reference"]
    set_now(AT_LUNCH + minutes(28))
    response = cancel(cat, token, delivered)
    assert (response.status_code, error_code(response)) == (409, "order_not_cancellable")
    assert "delivered" in response.json()["error"]["message"]

    set_now(AT_LUNCH + minutes(30))
    cancelled = _ordered(cat, token)["reference"]
    ok(cancel(cat, token, cancelled))
    response = cancel(cat, token, cancelled)
    assert (response.status_code, error_code(response)) == (409, "order_already_cancelled")
    set_now(ist(20, 0))  # long after the ETA: a cancelled order never moves on
    order = tracked(cat, token, cancelled)
    assert (order["status"], statuses(order)) == ("cancelled", ["placed", "cancelled"])
    assert tracked(cat, token, delivered)["status"] == "delivered"


def test_cancel_is_idempotent_with_a_key(cat: TestClient) -> None:
    token = shopper(cat)
    reference = _ordered(cat, token)["reference"]
    first = cancel(cat, token, reference, key="cancel-1")
    second = cancel(cat, token, reference, key="cancel-1")
    assert (first.status_code, second.status_code) == (200, 200)
    assert second.headers.get("Idempotency-Replayed") == "true"
    assert second.json()["cancelled_at"] == first.json()["cancelled_at"]


def test_cancel_reason_is_validated(cat: TestClient) -> None:
    token = shopper(cat)
    reference = _ordered(cat, token)["reference"]
    for body in ({"reason": "x" * 201}, {"reason": "bad\u202eorder"}, {"reason": ""},
                 {"reason": "ok", "refund": 100}):  # fmt: skip
        response = cancel(cat, token, reference, **body)
        assert response.status_code == 422, body
    assert tracked(cat, token, reference)["status"] == "placed"


# --- orders above ₹2,000 -------------------------------------------------------------------


def test_a_high_value_order_needs_a_second_explicit_confirmation(
    cat: TestClient, migrated_engine: Engine
) -> None:
    token = shopper(cat)
    ok(add(cat, token, EXPRESS_THALI, 5))
    body = previewed(cat, token)
    assert body["cart"]["pricing"]["total"] == HIGH_VALUE_TOTAL
    assert (body["stage"], body["requires_high_value_confirmation"]) == (
        "high_value_pending", True,
    )  # fmt: skip
    assert "confirm-high-value" in body["next_step"]
    confirmation_id = body["confirmation_id"]

    # The first approval alone never places the order.
    response = place(cat, token, confirmation_id)
    assert (response.status_code, error_code(response)) == (409, "high_value_confirmation_required")
    assert "₹2,146.00" in response.json()["error"]["message"]
    with Session(migrated_engine) as session:
        assert session.scalar(select(func.count()).select_from(Order)) == 0
    assert lines(view(cat, token)) == {EXPRESS_THALI: 5}

    # The amount must be repeated exactly; a wrong one does not burn the confirmation.
    for wrong in (2146.01, 2000, 2145.99):
        response = confirm_high_value(cat, token, confirmation_id, wrong)
        assert (response.status_code, error_code(response)) == (422, "high_value_total_mismatch")
    response = confirm_high_value(cat, token, confirmation_id, HIGH_VALUE_TOTAL)
    assert response.status_code == 200, response.text
    confirmed = response.json()
    assert (confirmed["stage"], confirmed["total"]) == ("high_value_confirmed", HIGH_VALUE_TOTAL)
    assert confirmed["high_value_confirmed_at"] == "2026-12-22T13:00:00+05:30"
    # Confirming twice is harmless.
    assert ok(confirm_high_value(cat, token, confirmation_id, 2146))["stage"] == (
        "high_value_confirmed"
    )

    order = placed(cat, token, confirmation_id)
    assert (order["is_high_value"], order["pricing"]["total"]) == (True, HIGH_VALUE_TOTAL)


def test_a_standard_order_does_not_take_a_second_confirmation(cat: TestClient) -> None:
    token = shopper(cat)
    ok(add(cat, token, MASALA_DOSA, 2))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    response = confirm_high_value(cat, token, confirmation_id, TWO_DOSAS_TOTAL)
    assert (response.status_code, error_code(response)) == (
        409, "high_value_confirmation_not_needed",
    )  # fmt: skip
    placed(cat, token, confirmation_id)  # still usable


def test_a_cart_change_after_the_second_confirmation_needs_both_again(cat: TestClient) -> None:
    token = shopper(cat)
    cart = ok(add(cat, token, EXPRESS_THALI, 5))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    ok(confirm_high_value(cat, token, confirmation_id, HIGH_VALUE_TOTAL))
    ok(patch(cat, token, item_id(cart, EXPRESS_THALI), quantity=6))
    response = place(cat, token, confirmation_id)
    assert (response.status_code, error_code(response)) == (409, "confirmation_invalidated")
    fresh = previewed(cat, token)
    assert fresh["stage"] == "high_value_pending"
    response = place(cat, token, fresh["confirmation_id"])
    assert error_code(response) == "high_value_confirmation_required"


def test_exactly_2000_is_standard_and_2120_needs_the_second_confirmation(
    cat: TestClient, app: Any, settings: Settings
) -> None:
    """ "Above ₹2,000" means strictly above. With fees set to zero, five
    express thalis cost exactly ₹2,000.00."""
    from app.api.deps import get_app_settings

    no_fees = settings.model_copy(
        update={
            "tax_rate_basis_points": 0,
            "delivery_fee_base_paise": 0,
            "delivery_fee_per_km_paise": 0,
        }
    )
    app.dependency_overrides[get_app_settings] = lambda: no_fees
    try:
        token = shopper(cat)
        ok(add(cat, token, EXPRESS_THALI, 5))
        body = previewed(cat, token)
        assert (body["cart"]["pricing"]["total_paise"], body["stage"]) == (200_000, "standard")
        order = placed(cat, token, body["confirmation_id"])  # one approval is enough
        assert order["is_high_value"] is False

        ok(add(cat, token, EXPRESS_THALI, 5))
        ok(add(cat, token, MASALA_DOSA, 1))  # ₹2,120.00
        body = previewed(cat, token)
        assert (body["cart"]["pricing"]["total_paise"], body["stage"]) == (
            212_000, "high_value_pending",
        )  # fmt: skip
        response = place(cat, token, body["confirmation_id"])
        assert error_code(response) == "high_value_confirmation_required"
    finally:
        app.dependency_overrides.pop(get_app_settings, None)


# --- the default budget vs an explicit order (official intent 5, D-053) ------------------


def test_a_large_quantity_never_raises_the_budget(cat: TestClient) -> None:
    token = shopper(cat, budget=400)
    response = add(cat, token, EXPRESS_THALI, 5)  # "10 portions" style request
    assert (response.status_code, error_code(response)) == (422, "budget_exceeded")
    assert "PUT /api/cart/budget-authorization" in response.json()["error"]["message"]
    cart = view(cat, token)
    assert cart["items"] == []
    assert (cart["budget"]["limit"], cart["budget"]["source"]) == (400.0, "profile_default_budget")


def test_an_explicit_authorization_allows_the_order_then_ends(
    cat: TestClient, set_now: SetNow
) -> None:
    token = shopper(cat, budget=400)
    cart = ok(authorize(cat, token, 2500))
    assert cart["budget"] == {
        "limit": 2500.0, "limit_paise": 250_000, "source": "order_budget_authorization",
        "remaining": 2500.0, "within_budget": True,
        "authorization_expires_at": "2026-12-22T13:30:00+05:30",
    }  # fmt: skip
    ok(add(cat, token, EXPRESS_THALI, 5))
    body = previewed(cat, token)
    assert body["spending_limit"]["budget"] == 2500.0
    assert body["spending_limit"]["budget_source"] == "order_budget_authorization"
    assert body["stage"] == "high_value_pending"  # the ₹2,000 step still applies
    ok(confirm_high_value(cat, token, body["confirmation_id"], HIGH_VALUE_TOTAL))
    placed(cat, token, body["confirmation_id"])

    # It was for that order only: the new cart is back on the default budget.
    after = view(cat, token)
    assert (after["budget"]["limit"], after["budget"]["source"]) == (
        400.0,
        "profile_default_budget",
    )
    assert error_code(add(cat, token, EXPRESS_THALI, 5)) == "budget_exceeded"


def test_an_authorization_never_raises_a_request_limit(cat: TestClient) -> None:
    token = shopper(cat, budget=400)
    ok(authorize(cat, token, 2500))
    ok(add(cat, token, EXPRESS_THALI, 2))  # 800 + 40 + 46 = 886
    response = preview(cat, token, max_total=300)  # "under 300" said in this request
    assert (response.status_code, error_code(response)) == (422, "request_limit_exceeded")
    assert previewed(cat, token, max_total=900)["spending_limit"]["effective_limit"] == 900.0


def test_an_authorization_expires(cat: TestClient, set_now: SetNow) -> None:
    token = shopper(cat, budget=400)
    ok(authorize(cat, token, 2500))
    ok(add(cat, token, EXPRESS_THALI, 2))
    set_now(AT_LUNCH + minutes(30))  # 1800 s later: expired
    cart = view(cat, token)
    assert (cart["budget"]["limit"], cart["budget"]["source"]) == (400.0, "profile_default_budget")
    assert [i["code"] for i in cart["issues"]] == ["budget_exceeded"]
    assert error_code(preview(cat, token)) == "budget_exceeded"


def test_an_authorization_made_after_the_preview_invalidates_it(cat: TestClient) -> None:
    token = shopper(cat, budget=400)
    ok(add(cat, token, MASALA_DOSA, 2))
    confirmation_id = previewed(cat, token)["confirmation_id"]
    ok(authorize(cat, token, 300))  # a budget change is a cart change (version +1)
    response = place(cat, token, confirmation_id)
    assert (response.status_code, error_code(response)) == (409, "confirmation_invalidated")


def test_revoking_or_clearing_ends_an_authorization(cat: TestClient) -> None:
    token = shopper(cat, budget=400)
    ok(authorize(cat, token, 2500))
    ok(add(cat, token, EXPRESS_THALI, 2))
    cart = ok(cat.delete("/api/cart/budget-authorization", headers=bearer(token)))
    assert (cart["budget"]["source"], cart["budget"]["authorization_expires_at"]) == (
        "profile_default_budget", None,
    )  # fmt: skip
    assert [i["code"] for i in cart["issues"]] == ["budget_exceeded"]

    ok(authorize(cat, token, 2500))
    cart = ok(clear(cat, token))
    assert cart["budget"]["source"] == "profile_default_budget"


def test_an_authorization_can_also_tighten(cat: TestClient) -> None:
    token = shopper(cat, budget=1000)
    ok(authorize(cat, token, 200))
    response = add(cat, token, MASALA_DOSA, 2)  # 298 > 200
    assert error_code(response) == "budget_exceeded"
    assert "you authorized for this order" in response.json()["error"]["message"]


def test_authorization_input_is_strict(cat: TestClient) -> None:
    token = shopper(cat, budget=400)
    for body in ({"max_total": 0}, {"max_total": -5}, {"max_total": 100_001},
                 {"max_total": "2500"}, {"max_total": True}, {"max_total": 10.005},
                 {}, {"max_total": 2500, "user_id": "x"}):  # fmt: skip
        response = cat.put("/api/cart/budget-authorization", json=body, headers=bearer(token))
        assert response.status_code == 422, body
    assert view(cat, token)["budget"]["source"] == "profile_default_budget"

"""Phase 6B database rules (migration 629ce2d60047), checked directly
against the database, below every Python-side check."""

from datetime import timedelta

import pytest
from sqlalchemy import Uuid, bindparam, text
from sqlalchemy.orm import Session

from app.db.types import UTCDateTime
from app.models import Cart, OrderConfirmation, OrderStatusEvent
from app.models.enums import ConfirmationStage, OrderEventSource, OrderStatus
from app.utils.time import utc_now
from tests.db_checks import raw_update, refused, unique
from tests.db_factory import add_cart, add_catalog, add_confirmation, add_order, add_user


@pytest.fixture
def order_setup(db_session: Session):
    _r1, _r2, d1, _d2, _d3 = add_catalog(db_session)
    user = add_user(db_session)
    order = add_order(db_session, user, [(d1, 2)])
    return db_session, user, order


def _add_event(session: Session, order_id, status: str) -> None:
    """Raw SQL: the ORM's enum check would refuse an unknown status first."""
    statement = text(
        "INSERT INTO order_status_events (order_id, status, source, occurred_at) "
        "VALUES (:o, :s, 'simulation', :t)"
    ).bindparams(bindparam("o", type_=Uuid), bindparam("t", type_=UTCDateTime))
    session.execute(statement, {"o": order_id, "s": status, "t": utc_now()})


def test_accepted_is_a_valid_order_and_event_status(order_setup) -> None:
    session, _user, order = order_setup
    order.status = OrderStatus.ACCEPTED
    order.events.append(
        OrderStatusEvent(status=OrderStatus.ACCEPTED, source=OrderEventSource.SIMULATION)
    )
    session.flush()
    session.refresh(order)
    assert order.status is OrderStatus.ACCEPTED
    assert [e.status for e in order.events] == [OrderStatus.PLACED, OrderStatus.ACCEPTED]


def test_unknown_statuses_are_still_refused(order_setup) -> None:
    session, _user, order = order_setup
    refused(session, lambda: raw_update(session, type(order), order.id, status="'shipped'"),
            "ck_orders_status")  # fmt: skip
    refused(session, lambda: _add_event(session, order.id, "teleported"),
            "ck_order_status_events_status")  # fmt: skip


def test_a_status_can_be_recorded_only_once_per_order(order_setup) -> None:
    session, _user, order = order_setup  # the factory recorded "placed"
    duplicate = unique("uq_order_status_events_order_id_status", "order_status_events.order_id")
    refused(session, lambda: _add_event(session, order.id, "placed"), duplicate)
    _add_event(session, order.id, "accepted")
    refused(session, lambda: _add_event(session, order.id, "accepted"), duplicate)


def test_a_budget_authorization_is_all_or_nothing(db_session: Session) -> None:
    add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    now = utc_now()
    for values in (
        {"budget_authorized_paise": 250_000},
        {"budget_authorized_paise": 250_000, "budget_authorized_at": now},
        {"budget_authorized_at": now, "budget_authorization_expires_at": now + timedelta(1)},
    ):

        def assign(values=values) -> None:
            for key, value in values.items():
                setattr(cart, key, value)

        refused(db_session, assign, "ck_carts_budget_authorization_complete")
        db_session.refresh(cart)


@pytest.mark.parametrize(
    ("amount", "expires_after", "why"),
    [
        (0, timedelta(minutes=30), "ck_carts_budget_authorization_positive"),
        (-100, timedelta(minutes=30), "ck_carts_budget_authorization_positive"),
        (250_000, timedelta(0), "ck_carts_budget_authorization_expires_after_grant"),
        (250_000, -timedelta(minutes=1), "ck_carts_budget_authorization_expires_after_grant"),
    ],
)
def test_budget_authorization_values(db_session: Session, amount, expires_after, why) -> None:
    add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    now = utc_now()

    def assign() -> None:
        cart.budget_authorized_paise = amount
        cart.budget_authorized_at = now
        cart.budget_authorization_expires_at = now + expires_after

    refused(db_session, assign, why)


def test_a_valid_budget_authorization_is_stored(db_session: Session) -> None:
    add_catalog(db_session)
    cart = add_cart(db_session, add_user(db_session))
    now = utc_now()
    cart.budget_authorized_paise = 250_000
    cart.budget_authorized_at = now
    cart.budget_authorization_expires_at = now + timedelta(minutes=30)
    db_session.flush()
    db_session.refresh(cart)
    assert cart.budget_authorized_paise == 250_000


def test_a_confirmation_total_can_never_exceed_its_request_limit(db_session: Session) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    cart = add_cart(db_session, user)
    confirmation = add_confirmation(
        db_session, user, cart, total_paise=29_800, max_total_paise=29_800
    )
    refused(db_session, lambda: raw_update(db_session, OrderConfirmation, confirmation.id,
                                           max_total_paise="29799"),
            "ck_order_confirmations_total_within_request_limit")  # fmt: skip
    refused(db_session, lambda: raw_update(db_session, OrderConfirmation, confirmation.id,
                                           max_total_paise="0", total_paise="0"),
            "ck_order_confirmations_")  # fmt: skip
    refused(db_session, lambda: add_confirmation(db_session, user, cart, total_paise=30_000,
                                                 max_total_paise=29_999),
            "ck_order_confirmations_total_within_request_limit")  # fmt: skip


def test_the_second_confirmation_cannot_predate_the_preview(db_session: Session) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    cart = add_cart(db_session, user)
    now = utc_now()
    confirmation = add_confirmation(db_session, user, cart, total_paise=250_000,
                                    created_at=now, updated_at=now)  # fmt: skip
    assert confirmation.stage is ConfirmationStage.HIGH_VALUE_PENDING

    def confirm_in_the_past() -> None:
        confirmation.stage = ConfirmationStage.HIGH_VALUE_CONFIRMED
        confirmation.high_value_confirmed_at = now - timedelta(seconds=1)

    refused(db_session, confirm_in_the_past,
            "ck_order_confirmations_high_value_confirmed_after_creation")  # fmt: skip


def test_new_columns_exist_with_null_defaults(db_session: Session) -> None:
    add_catalog(db_session)
    user = add_user(db_session)
    cart = add_cart(db_session, user)
    confirmation = add_confirmation(db_session, user, cart)
    statement = text(
        "SELECT max_total_paise, section_digests FROM order_confirmations WHERE id = :i"
    ).bindparams(bindparam("i", type_=Uuid))
    row = db_session.execute(statement, {"i": confirmation.id}).one()
    assert tuple(row) == (None, None)
    assert db_session.get(Cart, cart.id).budget_authorized_paise is None

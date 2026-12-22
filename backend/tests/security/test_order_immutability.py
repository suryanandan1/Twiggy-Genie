"""Placed orders are permanent, tamper-proof records.

Two independent layers are tested:

1. The ORM guard (``before_flush`` in app/models/order.py) stops app code
   before any SQL is sent, with a clear ImmutableRecordError.
2. Database triggers (initial migration) stop everything else, including
   raw SQL, with an IntegrityError.

Only the lifecycle columns (status, delivered_at, cancelled_at,
cancellation_reason, updated_at) of an order may change.
"""

from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import delete, literal_column, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import ImmutableRecordError, Order, OrderItem, OrderStatusEvent
from app.models.enums import OrderEventSource, OrderStatus
from app.utils.time import utc_now
from tests.db_factory import add_catalog, add_order, add_user


@pytest.fixture
def order(db_session: Session) -> Order:
    _, _, d1, d2, _ = add_catalog(db_session)
    return add_order(db_session, add_user(db_session), [(d1, 2), (d2, 1)])


def _orm_refuses(session: Session, change: Any) -> None:
    with pytest.raises(ImmutableRecordError), session.begin_nested():
        change()
        session.flush()


def _db_refuses(session: Session, statement: Any) -> None:
    expected = r"immutable|cannot be deleted|append-only"  # the trigger messages
    with pytest.raises(IntegrityError, match=expected), session.begin_nested():
        session.execute(statement)


# --- layer 1: ORM guard ------------------------------------------------------


@pytest.mark.parametrize(
    ("column", "value"),
    [
        ("total_paise", 1),
        ("subtotal_paise", 1),
        ("restaurant_name", "Someone Else"),
        ("delivery_address_text", "Elsewhere"),
        ("reference", "TG-CHANGED"),
    ],
)
def test_orm_refuses_changing_an_order_snapshot(
    db_session: Session, order: Order, column: str, value: Any
) -> None:
    _orm_refuses(db_session, lambda: setattr(order, column, value))


def test_orm_refuses_changing_or_deleting_order_items_and_events(
    db_session: Session, order: Order
) -> None:
    item, event = order.items[0], order.events[0]
    _orm_refuses(db_session, lambda: setattr(item, "quantity", 5))
    _orm_refuses(db_session, lambda: setattr(item, "unit_price_paise", 1))
    _orm_refuses(db_session, lambda: setattr(event, "note", "rewritten history"))
    _orm_refuses(db_session, lambda: db_session.delete(item))
    _orm_refuses(db_session, lambda: db_session.delete(event))
    _orm_refuses(db_session, lambda: db_session.delete(order))


def test_lifecycle_columns_can_change(db_session: Session, order: Order) -> None:
    order.status = OrderStatus.PREPARING
    order.events.append(
        OrderStatusEvent(status=OrderStatus.PREPARING, source=OrderEventSource.SIMULATION)
    )
    db_session.flush()

    order.status = OrderStatus.DELIVERED
    order.delivered_at = order.placed_at + timedelta(minutes=30)
    db_session.flush()
    db_session.refresh(order)
    assert order.status is OrderStatus.DELIVERED
    assert [e.status for e in order.events] == [OrderStatus.PLACED, OrderStatus.PREPARING]


def test_order_can_be_cancelled_with_a_reason(db_session: Session, order: Order) -> None:
    order.status = OrderStatus.CANCELLED
    order.cancelled_at = utc_now()
    order.cancellation_reason = "Customer cancelled before preparation"
    db_session.flush()


# --- layer 2: database triggers (raw SQL, no ORM guard) -----------------------


def test_db_accepts_rewriting_the_same_snapshot_value(db_session: Session, order: Order) -> None:
    """The trigger compares old and new values: writing an unchanged value
    (as some UPDATE statements do) is not an error."""
    table = Order.__table__
    db_session.execute(
        update(table).where(table.c.id == order.id).values(total_paise=table.c.total_paise)
    )


@pytest.mark.parametrize(
    ("column", "sql_value"),
    [
        ("restaurant_name", "'Someone Else'"),
        ("delivery_address_text", "'Elsewhere'"),
        ("reference", "'TG-FORGED'"),
        ("delivery_lat", "12.5"),
    ],
)
def test_db_refuses_changing_an_order_snapshot(
    db_session: Session, order: Order, column: str, sql_value: str
) -> None:
    table = Order.__table__
    _db_refuses(
        db_session,
        update(table).where(table.c.id == order.id).values({column: literal_column(sql_value)}),
    )


def test_db_refuses_changing_money_even_when_totals_stay_consistent(
    db_session: Session, order: Order
) -> None:
    """A raw UPDATE that keeps total = subtotal + taxes + fee (so every CHECK
    passes) is still refused: the trigger, not the CHECKs, protects it."""
    table = Order.__table__
    _db_refuses(
        db_session,
        update(table)
        .where(table.c.id == order.id)
        .values(subtotal_paise=table.c.subtotal_paise - 100, total_paise=table.c.total_paise - 100),
    )


def test_db_refuses_deleting_orders(db_session: Session, order: Order) -> None:
    _db_refuses(db_session, delete(Order.__table__).where(Order.__table__.c.id == order.id))


def test_db_refuses_changing_or_deleting_items_and_events(
    db_session: Session, order: Order
) -> None:
    items, events = OrderItem.__table__, OrderStatusEvent.__table__
    _db_refuses(db_session, update(items).where(items.c.order_id == order.id).values(quantity=9))
    _db_refuses(db_session, delete(items).where(items.c.order_id == order.id))
    _db_refuses(db_session, update(events).where(events.c.order_id == order.id).values(note="x"))
    _db_refuses(db_session, delete(events).where(events.c.order_id == order.id))


def test_db_allows_lifecycle_updates(db_session: Session, order: Order) -> None:
    table = Order.__table__
    now = utc_now()
    db_session.execute(
        update(table)
        .where(table.c.id == order.id)
        .values(status="cancelled", cancelled_at=now, cancellation_reason="test", updated_at=now)
    )
    db_session.expire(order)
    assert order.status is OrderStatus.CANCELLED

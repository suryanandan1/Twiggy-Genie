"""The simulated order lifecycle (app/domain/order_lifecycle.py): pure
functions of the placement snapshot and a clock, so every case is exact."""

from datetime import UTC, datetime, timedelta

import pytest

from app.domain import order_lifecycle as lifecycle
from app.domain.order_lifecycle import LIFECYCLE, Schedule, due_transitions, schedule
from app.models.enums import OrderStatus

PLACED_AT = datetime(2026, 12, 22, 7, 30, tzinfo=UTC)  # 13:00 IST


def _plan(prep: int = 12, travel: int = 16) -> Schedule:
    return schedule(PLACED_AT, prep, PLACED_AT + timedelta(minutes=prep + travel))


def _after(minutes: float) -> datetime:
    return PLACED_AT + timedelta(minutes=minutes)


def test_the_forward_path_has_five_steps_and_accepted_is_one_of_them() -> None:
    assert [s.value for s in LIFECYCLE] == [
        "placed", "accepted", "preparing", "out_for_delivery", "delivered",
    ]  # fmt: skip
    assert OrderStatus.CANCELLED not in LIFECYCLE
    assert {OrderStatus.DELIVERED, OrderStatus.CANCELLED} == lifecycle.TERMINAL_STATUSES
    assert set(lifecycle.STATUS_LABELS) == set(OrderStatus)


def test_schedule_of_a_typical_order() -> None:
    plan = _plan(prep=12, travel=16)
    assert plan == Schedule(
        placed_at=PLACED_AT,
        accepted_at=_after(1),
        preparing_at=_after(2),
        out_for_delivery_at=_after(12),
        delivered_at=_after(28),  # the ETA: prep + travel
    )


@pytest.mark.parametrize("prep", [1, 2, 3, 4, 5, 90])
def test_steps_are_strictly_ordered_even_for_very_short_prep(prep: int) -> None:
    plan = _plan(prep=prep, travel=0)
    times = [plan.at(status) for status in LIFECYCLE]
    assert times[:4] == sorted(set(times[:4]))  # placed < accepted < preparing < ready
    assert times[4] >= times[3]  # zero travel: delivered when ready


def test_short_prep_squeezes_the_first_steps_into_thirds() -> None:
    plan = _plan(prep=1, travel=5)
    assert plan.accepted_at == PLACED_AT + timedelta(seconds=20)
    assert plan.preparing_at == PLACED_AT + timedelta(seconds=40)
    assert plan.out_for_delivery_at == _after(1)


def test_an_eta_before_the_food_is_ready_cannot_reorder_the_steps() -> None:
    plan = schedule(PLACED_AT, 20, PLACED_AT + timedelta(minutes=5))
    assert plan.delivered_at == plan.out_for_delivery_at == _after(20)


def test_prep_must_be_positive() -> None:
    with pytest.raises(ValueError, match="at least 1"):
        schedule(PLACED_AT, 0, PLACED_AT)


def test_cancelled_has_no_scheduled_time() -> None:
    with pytest.raises(ValueError, match="not a step"):
        _plan().at(OrderStatus.CANCELLED)


@pytest.mark.parametrize(
    ("minutes", "expected"),
    [
        (0, []),
        (0.99, []),
        (1, ["accepted"]),
        (2, ["accepted", "preparing"]),
        (11.9, ["accepted", "preparing"]),
        (12, ["accepted", "preparing", "out_for_delivery"]),
        (27.9, ["accepted", "preparing", "out_for_delivery"]),
        (28, ["accepted", "preparing", "out_for_delivery", "delivered"]),
        (60 * 24, ["accepted", "preparing", "out_for_delivery", "delivered"]),
    ],
)
def test_due_transitions_never_skip_a_step(minutes: float, expected: list[str]) -> None:
    due = due_transitions(_plan(), OrderStatus.PLACED, _after(minutes))
    assert [status.value for status, _ in due] == expected
    plan = _plan()
    assert all(moment == plan.at(status) for status, moment in due)  # the SCHEDULED time


def test_due_transitions_continue_from_the_current_status() -> None:
    due = due_transitions(_plan(), OrderStatus.PREPARING, _after(30))
    assert [s for s, _ in due] == [OrderStatus.OUT_FOR_DELIVERY, OrderStatus.DELIVERED]
    assert due_transitions(_plan(), OrderStatus.PREPARING, _after(5)) == []


@pytest.mark.parametrize("terminal", [OrderStatus.DELIVERED, OrderStatus.CANCELLED])
def test_terminal_orders_never_move_again(terminal: OrderStatus) -> None:
    assert due_transitions(_plan(), terminal, _after(60 * 24 * 365)) == []
    assert lifecycle.next_step(_plan(), terminal) is None
    assert not lifecycle.can_cancel(terminal)
    assert lifecycle.cancellable_until(_plan(), terminal) is None


def test_next_step() -> None:
    assert lifecycle.next_step(_plan(), OrderStatus.PLACED) == (OrderStatus.ACCEPTED, _after(1))
    assert lifecycle.next_step(_plan(), OrderStatus.OUT_FOR_DELIVERY) == (
        OrderStatus.DELIVERED, _after(28),
    )  # fmt: skip


@pytest.mark.parametrize(
    ("status", "allowed"),
    [
        (OrderStatus.PLACED, True),
        (OrderStatus.ACCEPTED, True),
        (OrderStatus.PREPARING, False),
        (OrderStatus.OUT_FOR_DELIVERY, False),
        (OrderStatus.DELIVERED, False),
        (OrderStatus.CANCELLED, False),
    ],
)
def test_cancellation_rule(status: OrderStatus, allowed: bool) -> None:
    assert lifecycle.can_cancel(status) is allowed
    until = lifecycle.cancellable_until(_plan(), status)
    assert until == (_after(2) if allowed else None)


def test_the_same_order_always_has_the_same_timeline() -> None:
    assert _plan() == _plan()
    first = due_transitions(_plan(), OrderStatus.PLACED, _after(13))
    assert first == due_transitions(_plan(), OrderStatus.PLACED, _after(13))

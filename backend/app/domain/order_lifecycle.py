"""The simulated order lifecycle, calculated from timestamps (D-004, D-055).

No background worker moves orders along. An order's schedule is a pure
function of three values frozen at placement (``placed_at``,
``prep_minutes`` and ``estimated_delivery_at``), so the same order always
has the same timeline, whoever reads it and whenever::

    placed            at placed_at
    accepted          1 minute later
    preparing         2 minutes after placement
    out_for_delivery  when the food is ready: placed_at + prep_minutes
    delivered         at the estimated delivery time (prep + travel)

For very short preparation times the first two steps are squeezed to a
third and two thirds of the preparation time, so the steps keep their order.

When an order is read, every step that is due is saved once, in order, with
its SCHEDULED time (not the time of the read): reading an order hours later
still records accepted, preparing, out_for_delivery and delivered, each
with the time it happened. Nothing is skipped and nothing is repeated.

Cancellation (D-055): the customer can cancel while the order is ``placed``
or ``accepted``, i.e. until the kitchen starts preparing (2 minutes after
placement, at most). ``delivered`` and ``cancelled`` are terminal: nothing
happens after them.

Everything here is pure (no database, no clock), so it is easy to test.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta

from app.models.enums import OrderStatus

# The forward path, in order. CANCELLED is a separate exit, not a step.
LIFECYCLE: tuple[OrderStatus, ...] = (
    OrderStatus.PLACED,
    OrderStatus.ACCEPTED,
    OrderStatus.PREPARING,
    OrderStatus.OUT_FOR_DELIVERY,
    OrderStatus.DELIVERED,
)
TERMINAL_STATUSES = frozenset({OrderStatus.DELIVERED, OrderStatus.CANCELLED})
CANCELLABLE_STATUSES = frozenset({OrderStatus.PLACED, OrderStatus.ACCEPTED})

ACCEPT_AFTER = timedelta(minutes=1)
START_PREPARING_AFTER = timedelta(minutes=2)

STATUS_LABELS = {
    OrderStatus.PLACED: "Order placed",
    OrderStatus.ACCEPTED: "Accepted by the restaurant",
    OrderStatus.PREPARING: "Being prepared",
    OrderStatus.OUT_FOR_DELIVERY: "Out for delivery",
    OrderStatus.DELIVERED: "Delivered",
    OrderStatus.CANCELLED: "Cancelled",
}


@dataclass(frozen=True)
class Schedule:
    """When each forward step happens (UTC)."""

    placed_at: datetime
    accepted_at: datetime
    preparing_at: datetime
    out_for_delivery_at: datetime
    delivered_at: datetime

    def at(self, status: OrderStatus) -> datetime:
        times = {
            OrderStatus.PLACED: self.placed_at,
            OrderStatus.ACCEPTED: self.accepted_at,
            OrderStatus.PREPARING: self.preparing_at,
            OrderStatus.OUT_FOR_DELIVERY: self.out_for_delivery_at,
            OrderStatus.DELIVERED: self.delivered_at,
        }
        if status not in times:
            raise ValueError(f"{status} is not a step of the forward lifecycle")
        return times[status]


def schedule(placed_at: datetime, prep_minutes: int, estimated_delivery_at: datetime) -> Schedule:
    """The timeline of one order. ``prep_minutes`` must be at least 1."""
    if prep_minutes < 1:
        raise ValueError("prep_minutes must be at least 1")
    prep = timedelta(minutes=prep_minutes)
    accept = min(ACCEPT_AFTER, prep / 3)
    preparing = min(START_PREPARING_AFTER, prep * 2 / 3)
    ready = placed_at + prep
    return Schedule(
        placed_at=placed_at,
        accepted_at=placed_at + accept,
        preparing_at=placed_at + preparing,
        out_for_delivery_at=ready,
        # The ETA is prep + travel, so it is never before ``ready``; max()
        # keeps the order of steps even for inconsistent input.
        delivered_at=max(estimated_delivery_at, ready),
    )


def due_transitions(
    plan: Schedule, current: OrderStatus, now: datetime
) -> list[tuple[OrderStatus, datetime]]:
    """The steps after ``current`` that are due at ``now``, in order, each once.

    Terminal orders (delivered, cancelled) never move again.
    """
    if current in TERMINAL_STATUSES:
        return []
    position = LIFECYCLE.index(current)
    return [
        (status, plan.at(status)) for status in LIFECYCLE[position + 1 :] if plan.at(status) <= now
    ]


def next_step(plan: Schedule, current: OrderStatus) -> tuple[OrderStatus, datetime] | None:
    """The next forward step and its scheduled time (None when terminal)."""
    if current in TERMINAL_STATUSES:
        return None
    following = LIFECYCLE[LIFECYCLE.index(current) + 1]
    return following, plan.at(following)


def can_cancel(status: OrderStatus) -> bool:
    return status in CANCELLABLE_STATUSES


def cancellable_until(plan: Schedule, current: OrderStatus) -> datetime | None:
    """The moment cancelling stops being possible (the kitchen starts)."""
    return plan.preparing_at if can_cancel(current) else None

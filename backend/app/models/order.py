"""Orders, their items and status history, and order confirmations.

**Immutable snapshots.** An order copies everything it needs at placement
(dish names, prices, allergens, the delivery address, the totals), so later
menu or profile changes never alter what was ordered. These copies are
protected twice:

1. In Python: ``_protect_order_records`` (below) runs before every flush and
   raises ``ImmutableRecordError`` if code tries to change a snapshot column,
   edit an order item or status event, or delete any of them.
2. In the database: triggers created by the migration reject the same
   UPDATEs and DELETEs, even from raw SQL.

Only the lifecycle columns in ``MUTABLE_ORDER_COLUMNS`` may change.

**Money** is integer paise everywhere (app/domain/money.py).
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    event,
    inspect,
)
from sqlalchemy.orm import Mapped, Session, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.domain.money import HIGH_VALUE_THRESHOLD_PAISE
from app.models.cart import MAX_ITEM_QUANTITY
from app.models.enums import (
    AddressLocationSource,
    AllergenStatus,
    City,
    ConfirmationStage,
    OrderEventSource,
    OrderStatus,
    VegType,
    db_enum,
)
from app.utils.time import utc_now

if TYPE_CHECKING:
    from app.models.cart import Cart
    from app.models.user import User

DIGEST_HEX_LENGTH = 64  # SHA-256 in hexadecimal

# The only order columns that may change after placement.
MUTABLE_ORDER_COLUMNS = frozenset(
    {"status", "delivered_at", "cancelled_at", "cancellation_reason", "updated_at"}
)


class ImmutableRecordError(Exception):
    """Code tried to change or delete part of a placed order."""


class OrderConfirmation(TimestampMixin, Base):
    """A short-lived, single-use permission to place one exact cart.

    Any change to the cart invalidates its open confirmations
    (``invalidated_at``), on top of the version check.

    The secret confirmation id is given to the user/agent ONCE and never
    stored: only its SHA-256 ``token_digest`` is, so a database leak does not
    leak usable confirmations. The row pins the cart, its version and a
    fingerprint of its contents, and the total; ``place_order`` must find all
    of them unchanged, the row unexpired, and ``consumed_at`` empty.

    Orders above ₹2,000 need a second explicit confirmation: ``stage`` goes
    from ``high_value_pending`` to ``high_value_confirmed`` (M5).
    """

    __tablename__ = "order_confirmations"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    token_digest: Mapped[str] = mapped_column(String(DIGEST_HEX_LENGTH), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id", ondelete="CASCADE"), index=True
    )
    cart_version: Mapped[int] = mapped_column(Integer)
    cart_fingerprint: Mapped[str] = mapped_column(String(DIGEST_HEX_LENGTH))
    total_paise: Mapped[int] = mapped_column(Integer)
    stage: Mapped[ConfirmationStage] = mapped_column(db_enum(ConfirmationStage, "stage"))
    expires_at: Mapped[datetime] = mapped_column()
    high_value_confirmed_at: Mapped[datetime | None] = mapped_column()
    consumed_at: Mapped[datetime | None] = mapped_column()
    # Set when the cart changes after the preview (D-047): the confirmation
    # can then never be used, and the agent can say why ("preview again").
    invalidated_at: Mapped[datetime | None] = mapped_column()
    # A spending limit stated in THIS request ("under 300"), D-054. It can
    # only tighten the budget, and the database refuses a total above it.
    max_total_paise: Mapped[int | None] = mapped_column(Integer)
    # SHA-256 of each part of what was previewed: {"cart": ..., "prices": ...,
    # "menu": ..., "profile": ..., "address": ...} (D-052). No personal data,
    # only digests; place_order recomputes them to say exactly what changed.
    section_digests: Mapped[dict[str, str] | None] = mapped_column(JSON)

    user: Mapped["User"] = relationship(back_populates="confirmations")
    cart: Mapped["Cart"] = relationship()
    order: Mapped["Order | None"] = relationship(back_populates="confirmation")

    __table_args__ = (
        CheckConstraint(f"length(token_digest) = {DIGEST_HEX_LENGTH}", name="token_digest_length"),
        CheckConstraint(
            f"length(cart_fingerprint) = {DIGEST_HEX_LENGTH}", name="cart_fingerprint_length"
        ),
        CheckConstraint("cart_version >= 1", name="cart_version_positive"),
        CheckConstraint("total_paise > 0", name="total_positive"),
        CheckConstraint("expires_at > created_at", name="expires_after_creation"),
        CheckConstraint(
            "consumed_at IS NULL OR consumed_at >= created_at", name="consumed_after_creation"
        ),
        CheckConstraint(
            "invalidated_at IS NULL OR invalidated_at >= created_at",
            name="invalidated_after_creation",
        ),
        # A confirmation is used OR invalidated, never both.
        CheckConstraint(
            "consumed_at IS NULL OR invalidated_at IS NULL", name="consumed_or_invalidated"
        ),
        # Above ₹2,000 a confirmation can never be a plain "standard" one.
        CheckConstraint(
            f"(total_paise > {HIGH_VALUE_THRESHOLD_PAISE}) = (stage <> 'standard')",
            name="high_value_stage_matches_total",
        ),
        CheckConstraint(
            "(stage = 'high_value_confirmed') = (high_value_confirmed_at IS NOT NULL)",
            name="high_value_confirmed_has_timestamp",
        ),
        CheckConstraint(
            "high_value_confirmed_at IS NULL OR high_value_confirmed_at >= created_at",
            name="high_value_confirmed_after_creation",
        ),
        CheckConstraint(
            "max_total_paise IS NULL OR (max_total_paise > 0 AND total_paise <= max_total_paise)",
            name="total_within_request_limit",
        ),
        Index("ix_order_confirmations_user_id_expires_at", "user_id", "expires_at"),
    )


class Order(TimestampMixin, Base):
    __tablename__ = "orders"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    # Human-friendly, unique, random (not sequential) reference, e.g. "TG-7KQ29XMB".
    reference: Mapped[str] = mapped_column(String(20), unique=True)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="RESTRICT"))
    # UNIQUE: one cart can become at most one order (no double placement).
    cart_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("carts.id", ondelete="RESTRICT"), unique=True
    )
    # UNIQUE: a confirmation can be used for at most one order.
    confirmation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("order_confirmations.id", ondelete="RESTRICT"), unique=True
    )
    restaurant_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("restaurants.id", ondelete="RESTRICT")
    )
    restaurant_name: Mapped[str] = mapped_column(String(120))
    status: Mapped[OrderStatus] = mapped_column(
        db_enum(OrderStatus, "status"), default=OrderStatus.PLACED, index=True
    )

    # Delivery address snapshot (the saved address may change or be deleted).
    delivery_address_text: Mapped[str] = mapped_column(Text)
    delivery_city: Mapped[City] = mapped_column(db_enum(City, "delivery_city"))
    delivery_lat: Mapped[float] = mapped_column(Float)
    delivery_lng: Mapped[float] = mapped_column(Float)
    delivery_location_source: Mapped[AddressLocationSource] = mapped_column(
        db_enum(AddressLocationSource, "delivery_location_source")
    )

    # ETA snapshot: README rule ETA = prep time + travel time.
    distance_km: Mapped[float] = mapped_column(Float)
    prep_minutes: Mapped[int] = mapped_column(Integer)
    travel_minutes: Mapped[int] = mapped_column(Integer)
    estimated_delivery_at: Mapped[datetime] = mapped_column()

    # Money snapshot, integer paise.
    subtotal_paise: Mapped[int] = mapped_column(Integer)
    taxes_paise: Mapped[int] = mapped_column(Integer, default=0)
    delivery_fee_paise: Mapped[int] = mapped_column(Integer, default=0)
    total_paise: Mapped[int] = mapped_column(Integer)
    is_high_value: Mapped[bool] = mapped_column()

    placed_at: Mapped[datetime] = mapped_column(default=utc_now)
    # Lifecycle columns: the only ones that may change (MUTABLE_ORDER_COLUMNS).
    delivered_at: Mapped[datetime | None] = mapped_column()
    cancelled_at: Mapped[datetime | None] = mapped_column()
    cancellation_reason: Mapped[str | None] = mapped_column(String(200))

    user: Mapped["User"] = relationship(back_populates="orders")
    confirmation: Mapped[OrderConfirmation] = relationship(back_populates="order")
    items: Mapped[list["OrderItem"]] = relationship(
        back_populates="order", order_by="OrderItem.line_number", passive_deletes="all"
    )
    events: Mapped[list["OrderStatusEvent"]] = relationship(
        back_populates="order", order_by="OrderStatusEvent.id", passive_deletes="all"
    )

    __table_args__ = (
        CheckConstraint("length(reference) >= 6", name="reference_length"),
        CheckConstraint("subtotal_paise > 0", name="subtotal_positive"),
        CheckConstraint("taxes_paise >= 0", name="taxes_not_negative"),
        CheckConstraint("delivery_fee_paise >= 0", name="delivery_fee_not_negative"),
        CheckConstraint(
            "total_paise = subtotal_paise + taxes_paise + delivery_fee_paise",
            name="total_is_sum_of_parts",
        ),
        CheckConstraint(
            f"is_high_value = (total_paise > {HIGH_VALUE_THRESHOLD_PAISE})",
            name="high_value_flag_matches_total",
        ),
        CheckConstraint("distance_km >= 0", name="distance_not_negative"),
        CheckConstraint("prep_minutes >= 1", name="prep_minutes_positive"),
        CheckConstraint("travel_minutes >= 0", name="travel_minutes_not_negative"),
        CheckConstraint("estimated_delivery_at >= placed_at", name="eta_after_placement"),
        CheckConstraint("delivery_lat BETWEEN -90 AND 90", name="delivery_lat_range"),
        CheckConstraint("delivery_lng BETWEEN -180 AND 180", name="delivery_lng_range"),
        CheckConstraint(
            "(status = 'delivered') = (delivered_at IS NOT NULL)", name="delivered_has_timestamp"
        ),
        CheckConstraint(
            "(status = 'cancelled') = (cancelled_at IS NOT NULL)", name="cancelled_has_timestamp"
        ),
        CheckConstraint(
            "cancellation_reason IS NULL OR status = 'cancelled'",
            name="reason_only_when_cancelled",
        ),
        CheckConstraint(
            "delivered_at IS NULL OR delivered_at >= placed_at", name="delivered_after_placement"
        ),
        CheckConstraint(
            "cancelled_at IS NULL OR cancelled_at >= placed_at", name="cancelled_after_placement"
        ),
        Index("ix_orders_user_id_placed_at", "user_id", "placed_at"),
    )


class OrderItem(Base):
    """One line of a placed order: a frozen copy of the dish at that moment."""

    __tablename__ = "order_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"))
    line_number: Mapped[int] = mapped_column(Integer)
    dish_id: Mapped[str] = mapped_column(
        String(10), ForeignKey("dishes.id", ondelete="RESTRICT"), index=True
    )
    dish_name: Mapped[str] = mapped_column(String(120))
    unit_price_paise: Mapped[int] = mapped_column(Integer)
    quantity: Mapped[int] = mapped_column(Integer)
    line_total_paise: Mapped[int] = mapped_column(Integer)
    veg_type: Mapped[VegType | None] = mapped_column(db_enum(VegType, "veg_type"))
    jain_friendly: Mapped[bool | None] = mapped_column()
    allergen_status: Mapped[AllergenStatus] = mapped_column(
        db_enum(AllergenStatus, "allergen_status")
    )
    # Sorted canonical allergen codes at the time of ordering (JSON list).
    allergens: Mapped[list[str]] = mapped_column(JSON, default=list)
    created_at: Mapped[datetime] = mapped_column(default=utc_now)

    order: Mapped[Order] = relationship(back_populates="items")

    __table_args__ = (
        CheckConstraint("line_number >= 1", name="line_number_positive"),
        CheckConstraint("unit_price_paise > 0", name="unit_price_positive"),
        CheckConstraint(f"quantity BETWEEN 1 AND {MAX_ITEM_QUANTITY}", name="quantity_range"),
        CheckConstraint(
            "line_total_paise = unit_price_paise * quantity", name="line_total_is_price_x_qty"
        ),
        UniqueConstraint("order_id", "line_number"),
        UniqueConstraint("order_id", "dish_id"),
    )


class OrderStatusEvent(Base):
    """Append-only history of an order's status changes."""

    __tablename__ = "order_status_events"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    order_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("orders.id", ondelete="RESTRICT"))
    status: Mapped[OrderStatus] = mapped_column(db_enum(OrderStatus, "status"))
    source: Mapped[OrderEventSource] = mapped_column(db_enum(OrderEventSource, "source"))
    note: Mapped[str | None] = mapped_column(String(200))
    occurred_at: Mapped[datetime] = mapped_column(default=utc_now)

    order: Mapped[Order] = relationship(back_populates="events")

    __table_args__ = (
        Index("ix_order_status_events_order_id_occurred_at", "order_id", "occurred_at"),
        # The lifecycle never repeats a status, so each happens at most once:
        # two simultaneous readers can never record the same transition twice.
        UniqueConstraint("order_id", "status"),
    )


# ---------------------------------------------------------------------------
# Python-side immutability guard (the database triggers are the second layer)
# ---------------------------------------------------------------------------


def _changed_columns(instance: Any) -> set[str]:
    state = inspect(instance)
    return {
        attr.key
        for attr in state.mapper.column_attrs
        if state.attrs[attr.key].history.has_changes()
    }


@event.listens_for(Session, "before_flush")
def _protect_order_records(session: Session, _flush_context: Any, _instances: Any) -> None:
    for instance in session.deleted:
        if isinstance(instance, Order | OrderItem | OrderStatusEvent):
            raise ImmutableRecordError(
                f"{type(instance).__name__} rows cannot be deleted; orders are permanent records"
            )
    for instance in session.dirty:
        if isinstance(instance, OrderItem | OrderStatusEvent) and _changed_columns(instance):
            raise ImmutableRecordError(f"{type(instance).__name__} rows cannot be changed")
        if isinstance(instance, Order):
            forbidden = _changed_columns(instance) - MUTABLE_ORDER_COLUMNS
            if forbidden:
                raise ImmutableRecordError(
                    f"order snapshot columns cannot be changed: {sorted(forbidden)}"
                )

"""Carts and cart items.

Rules the DATABASE enforces (not only the services):

1. **One active cart per user**: a partial unique index on
   ``carts(user_id) WHERE status = 'active'``. Old carts stay as
   ``checked_out`` or ``abandoned``.
2. **One restaurant per cart** (documented policy, D-022): every item
   carries ``restaurant_id`` and two composite foreign keys prove that it
   matches both the dish's restaurant and the cart's restaurant. To switch
   restaurant, the services empty the cart first.
3. **Sensible quantities**: ``1 <= quantity <= MAX_ITEM_QUANTITY``, and a
   dish appears at most once per cart (change the quantity instead).
4. **Optimistic locking**: ``version`` goes up on every change to the cart
   row (SQLAlchemy ``version_id_col``). A confirmation remembers the version
   it was issued for, so a cart edited after the preview is detected. The
   services "touch" the cart whenever its items change.
5. **Budget authorization** (Phase 6B, D-053): the three
   ``budget_authorized*`` columns are all set or all NULL, the amount is
   positive and the expiry comes after the grant.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import CartStatus, db_enum

if TYPE_CHECKING:
    from app.models.catalog import Dish, Restaurant
    from app.models.user import User

MAX_ITEM_QUANTITY = 50  # per dish line; a bulk office order of 10 fits easily


class Cart(TimestampMixin, Base):
    __tablename__ = "carts"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    status: Mapped[CartStatus] = mapped_column(
        db_enum(CartStatus, "status"), default=CartStatus.ACTIVE
    )
    # NULL while the cart is empty; set by the first item.
    restaurant_id: Mapped[str | None] = mapped_column(
        String(10), ForeignKey("restaurants.id", ondelete="RESTRICT")
    )
    version: Mapped[int] = mapped_column(Integer)
    checked_out_at: Mapped[datetime | None] = mapped_column()
    # An explicit, user-given order budget for THIS cart only (D-053): the
    # payable total it may reach, replacing the profile's default budget
    # until it expires or the cart is checked out. Never set implicitly
    # (a large quantity is not an authorization). All three set, or none.
    budget_authorized_paise: Mapped[int | None] = mapped_column(Integer)
    budget_authorized_at: Mapped[datetime | None] = mapped_column()
    budget_authorization_expires_at: Mapped[datetime | None] = mapped_column()

    user: Mapped["User"] = relationship(back_populates="carts", foreign_keys=[user_id])
    restaurant: Mapped["Restaurant | None"] = relationship()
    items: Mapped[list["CartItem"]] = relationship(
        back_populates="cart",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="CartItem.cart_id",
        order_by="CartItem.id",
    )

    __mapper_args__ = {"version_id_col": version}  # noqa: RUF012

    __table_args__ = (
        CheckConstraint("version >= 1", name="version_positive"),
        CheckConstraint(
            "(status = 'checked_out') = (checked_out_at IS NOT NULL)",
            name="checked_out_has_timestamp",
        ),
        CheckConstraint(
            "(budget_authorized_paise IS NULL) = (budget_authorized_at IS NULL) "
            "AND (budget_authorized_paise IS NULL) = (budget_authorization_expires_at IS NULL)",
            name="budget_authorization_complete",
        ),
        CheckConstraint(
            "budget_authorized_paise IS NULL OR budget_authorized_paise > 0",
            name="budget_authorization_positive",
        ),
        CheckConstraint(
            "budget_authorization_expires_at IS NULL "
            "OR budget_authorization_expires_at > budget_authorized_at",
            name="budget_authorization_expires_after_grant",
        ),
        # Target of the composite foreign key from cart_items.
        UniqueConstraint("id", "restaurant_id"),
        Index("ix_carts_user_id_status", "user_id", "status"),
        Index(
            "uq_carts_one_active_per_user",
            "user_id",
            unique=True,
            sqlite_where=text("status = 'active'"),
            postgresql_where=text("status = 'active'"),
        ),
    )


class CartItem(TimestampMixin, Base):
    __tablename__ = "cart_items"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    cart_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("carts.id", ondelete="CASCADE"))
    dish_id: Mapped[str] = mapped_column(String(10))
    restaurant_id: Mapped[str] = mapped_column(String(10))
    quantity: Mapped[int] = mapped_column(Integer)
    # Extension point for group ordering (bonus feature): who added the item.
    # Today always the cart owner. SET NULL keeps the item if that user goes.
    added_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL")
    )

    cart: Mapped[Cart] = relationship(back_populates="items", foreign_keys=[cart_id])
    dish: Mapped["Dish"] = relationship(
        primaryjoin="CartItem.dish_id == Dish.id",
        foreign_keys=[dish_id],
        viewonly=True,
    )

    __table_args__ = (
        CheckConstraint(f"quantity BETWEEN 1 AND {MAX_ITEM_QUANTITY}", name="quantity_range"),
        UniqueConstraint("cart_id", "dish_id"),
        # The dish exists AND belongs to restaurant_id.
        ForeignKeyConstraint(
            ["dish_id", "restaurant_id"],
            ["dishes.id", "dishes.restaurant_id"],
            ondelete="RESTRICT",
        ),
        # The cart's restaurant is this item's restaurant.
        ForeignKeyConstraint(
            ["cart_id", "restaurant_id"],
            ["carts.id", "carts.restaurant_id"],
            ondelete="CASCADE",
        ),
        Index("ix_cart_items_dish_id", "dish_id"),
    )

"""Users, their food profile and their delivery addresses.

Deletion policy (ARCHITECTURE.md, "Deletion policies"):
- Deleting a user deletes their personal data with it (ON DELETE CASCADE):
  profile, allergens, addresses, carts, confirmations, conversations.
- A user who has ORDERS cannot be deleted (orders.user_id is ON DELETE
  RESTRICT): orders are financial records. Deactivate the account instead
  (``is_active = False``).
"""

import uuid
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    CheckConstraint,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin
from app.models.enums import AccountType, AddressLocationSource, Allergen, City, Diet, db_enum

if TYPE_CHECKING:
    from app.models.cart import Cart
    from app.models.conversation import Conversation
    from app.models.order import Order, OrderConfirmation

# A default budget is optional; when set it must be a sensible amount.
MAX_DEFAULT_BUDGET_PAISE = 100_000 * 100  # ₹1,00,000


class User(TimestampMixin, Base):
    __tablename__ = "users"

    # Random UUIDs, not 1, 2, 3...: ids that appear in tokens and URLs must
    # not be guessable or reveal how many users exist.
    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    account_type: Mapped[AccountType] = mapped_column(
        db_enum(AccountType, "account_type"), default=AccountType.REGISTERED
    )
    # Stored lower-case; NULL for evaluation users (they log in by token only).
    email: Mapped[str | None] = mapped_column(String(254), unique=True)
    # A password HASH (never the password). NULL for evaluation users.
    password_hash: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    # Every access token carries the version it was issued with. Logout adds
    # 1, which makes every earlier token of this user invalid at once (D-031).
    token_version: Mapped[int] = mapped_column(Integer, default=1, server_default=text("1"))

    profile: Mapped["UserProfile | None"] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    addresses: Mapped[list["DeliveryAddress"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    carts: Mapped[list["Cart"]] = relationship(
        back_populates="user",
        cascade="all, delete-orphan",
        passive_deletes=True,
        foreign_keys="Cart.user_id",
    )
    confirmations: Mapped[list["OrderConfirmation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan", passive_deletes=True
    )
    # passive_deletes="all": the ORM must never touch orders when a user is
    # deleted; the database's ON DELETE RESTRICT then refuses the delete.
    orders: Mapped[list["Order"]] = relationship(back_populates="user", passive_deletes="all")

    __table_args__ = (
        CheckConstraint(
            "account_type <> 'registered' OR (email IS NOT NULL AND password_hash IS NOT NULL)",
            name="registered_user_has_credentials",
        ),
        CheckConstraint("email IS NULL OR email = lower(email)", name="email_is_lowercase"),
    )


class UserProfile(TimestampMixin, Base):
    """Food profile, one per user. Empty fields mean "not set yet": the
    services must ask instead of assuming (an unset diet is NOT nonveg)."""

    __tablename__ = "user_profiles"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    display_name: Mapped[str | None] = mapped_column(String(100))
    diet: Mapped[Diet | None] = mapped_column(db_enum(Diet, "diet"))
    city: Mapped[City | None] = mapped_column(db_enum(City, "city"))
    default_budget_paise: Mapped[int | None] = mapped_column(Integer)
    # Real allergies the dataset cannot check (fish, sesame, ...), as the
    # canonical words of UNSUPPORTED_ALLERGEN_SYNONYMS. Kept, never dropped:
    # policy P12 needs them to refuse to call any dish safe for this person.
    untracked_allergens: Mapped[list[str]] = mapped_column(
        JSON, default=list, server_default=text("'[]'")
    )
    # Extension point for "preference memory" (good-to-have): favourite
    # cuisines, spice tolerance... Free-form JSON until a feature needs a
    # real schema; nothing here is used for safety decisions.
    preferences: Mapped[dict[str, Any]] = mapped_column(JSON, default=dict)

    user: Mapped[User] = relationship(back_populates="profile")
    allergen_rows: Mapped[list["UserAllergen"]] = relationship(
        back_populates="profile", cascade="all, delete-orphan", passive_deletes=True
    )

    @property
    def allergens(self) -> set[Allergen]:
        return {row.allergen for row in self.allergen_rows}

    __table_args__ = (
        CheckConstraint(
            f"default_budget_paise IS NULL OR "
            f"(default_budget_paise > 0 AND default_budget_paise <= {MAX_DEFAULT_BUDGET_PAISE})",
            name="default_budget_range",
        ),
    )


class UserAllergen(Base):
    """One row per allergen a user must avoid (canonical codes only).

    A row per allergen, not a JSON list, so the database can check every value
    and queries can join on it. Allergens the dataset cannot track (fish,
    sesame...) cannot be stored here; they go to
    ``UserProfile.untracked_allergens`` (policy P12).
    """

    __tablename__ = "user_allergens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("user_profiles.user_id", ondelete="CASCADE"), primary_key=True
    )
    allergen: Mapped[Allergen] = mapped_column(db_enum(Allergen, "allergen"), primary_key=True)

    profile: Mapped[UserProfile] = relationship(back_populates="allergen_rows")


class DeliveryAddress(TimestampMixin, Base):
    """A saved address. Coordinates are always present: either given by the
    user, or the city's reference point (policy P05) when they gave none."""

    __tablename__ = "delivery_addresses"

    id: Mapped[uuid.UUID] = mapped_column(Uuid, primary_key=True, default=uuid.uuid4)
    user_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    label: Mapped[str] = mapped_column(String(50), default="Home")
    line1: Mapped[str] = mapped_column(String(200))
    line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[City] = mapped_column(db_enum(City, "city"))
    pincode: Mapped[str | None] = mapped_column(String(6))
    lat: Mapped[float] = mapped_column(Float)
    lng: Mapped[float] = mapped_column(Float)
    location_source: Mapped[AddressLocationSource] = mapped_column(
        db_enum(AddressLocationSource, "location_source")
    )
    is_default: Mapped[bool] = mapped_column(default=False)

    user: Mapped[User] = relationship(back_populates="addresses")

    __table_args__ = (
        CheckConstraint("lat BETWEEN -90 AND 90", name="lat_range"),
        CheckConstraint("lng BETWEEN -180 AND 180", name="lng_range"),
        CheckConstraint("pincode IS NULL OR length(pincode) = 6", name="pincode_length"),
        CheckConstraint("length(line1) > 0", name="line1_not_empty"),
        # At most one default address per user.
        Index(
            "uq_delivery_addresses_one_default_per_user",
            "user_id",
            unique=True,
            sqlite_where=text("is_default"),
            postgresql_where=text("is_default"),
        ),
    )

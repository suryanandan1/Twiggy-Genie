"""Enumerations stored in the database, and how they are stored.

Every enum column is a plain VARCHAR with a CHECK constraint listing the
allowed values (``native_enum=False``), not a PostgreSQL ``CREATE TYPE``:
- it works the same on SQLite and PostgreSQL;
- adding a value later is a simple migration (no ALTER TYPE);
- the database still rejects any value that is not in the list.

The food vocabulary (Diet, Allergen, VegType, City) is reused from
``app/domain`` so the dataset pipeline, the database and the services all
share one definition.
"""

from enum import StrEnum

from sqlalchemy import Enum as SAEnum

from app.domain.dietary import Allergen, Diet, VegType
from app.domain.geography import City

__all__ = [
    "AccountType",
    "AddressLocationSource",
    "Allergen",
    "AllergenStatus",
    "CartStatus",
    "City",
    "ConfirmationStage",
    "ConversationState",
    "Diet",
    "MessageRole",
    "OrderEventSource",
    "OrderStatus",
    "RestaurantLocationSource",
    "VegType",
    "db_enum",
]


class AccountType(StrEnum):
    REGISTERED = "registered"  # signed up with email + password
    EVAL = "eval"  # created by POST /api/eval/token for one evaluation run


class AllergenStatus(StrEnum):
    DECLARED = "declared"  # the dataset gave an allergen list (possibly empty)
    UNKNOWN = "unknown"  # no list: never treat as safe (policy P08)


class RestaurantLocationSource(StrEnum):
    DATASET = "dataset"
    SIMULATED_CITY_REFERENCE = "simulated_city_reference"  # policy P04


class AddressLocationSource(StrEnum):
    USER_PROVIDED = "user_provided"  # coordinates given by the user / browser
    CITY_REFERENCE = "city_reference"  # no coordinates given: policy P05


class CartStatus(StrEnum):
    ACTIVE = "active"  # at most one per user (partial unique index)
    CHECKED_OUT = "checked_out"  # an order was placed from it
    ABANDONED = "abandoned"  # replaced or cleared; kept for history


class OrderStatus(StrEnum):
    """placed -> accepted -> preparing -> out_for_delivery -> delivered,
    or cancelled (only from placed or accepted). delivered and cancelled are
    terminal (app/domain/order_lifecycle.py, D-055)."""

    PLACED = "placed"
    ACCEPTED = "accepted"  # the restaurant accepted the order (Phase 6B)
    PREPARING = "preparing"
    OUT_FOR_DELIVERY = "out_for_delivery"
    DELIVERED = "delivered"
    CANCELLED = "cancelled"


class OrderEventSource(StrEnum):
    USER = "user"  # the customer did it (e.g. cancel)
    SYSTEM = "system"  # placement, validation
    SIMULATION = "simulation"  # the simulated lifecycle moved the order on


class ConfirmationStage(StrEnum):
    STANDARD = "standard"  # total <= ₹2,000: one explicit confirmation
    HIGH_VALUE_PENDING = "high_value_pending"  # > ₹2,000: needs a second confirmation
    HIGH_VALUE_CONFIRMED = "high_value_confirmed"  # second confirmation given


class ConversationState(StrEnum):
    """Where a conversation is in checkout (app/agent/checkout.py)."""

    SHOPPING = "shopping"  # no preview is waiting
    PREVIEW_READY = "preview_ready"  # previewed, not yet shown to the user
    AWAITING_CONFIRMATION = "awaiting_confirmation"  # shown: waiting for a yes
    AWAITING_HIGH_VALUE_CONFIRMATION = "awaiting_high_value_confirmation"  # second yes
    ORDER_PLACED = "order_placed"  # checkout completed


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    TOOL = "tool"  # the result of a tool call made by the assistant


def db_enum(enum_class: type[StrEnum], name: str) -> SAEnum:
    """A new VARCHAR + CHECK column type for ``enum_class``.

    ``name`` becomes the CHECK constraint name (``ck_<table>_<name>``). A new
    type object is built for every column on purpose: SQLAlchemy attaches the
    CHECK constraint to the table of the column that uses the object.
    """
    values = [member.value for member in enum_class]
    return SAEnum(
        enum_class,
        name=name,
        native_enum=False,
        create_constraint=True,
        validate_strings=True,
        length=max(len(value) for value in values),
        values_callable=lambda members: [member.value for member in members],
    )

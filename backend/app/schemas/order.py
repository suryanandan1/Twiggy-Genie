"""Request and response models of the order endpoints (/api/orders).

Requests are strict (unknown fields are a 422): a body can never carry a
price, a total, a user id, a stage or ``skip_confirmation``. Everything that
matters is recomputed by the server from the cart, the menu and the profile.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, StringConstraints

from app.domain.dietary import VegType
from app.models.enums import (
    AllergenStatus,
    City,
    ConfirmationStage,
    OrderEventSource,
    OrderStatus,
)
from app.schemas.cart import CartOut
from app.schemas.fields import BudgetIn, reject_control_characters

# What a confirmation id looks like: "tgc_" + 43 URL-safe characters
# (secrets.token_urlsafe(32): 256 random bits).
CONFIRMATION_PREFIX = "tgc_"
CONFIRMATION_ID_PATTERN = r"^tgc_[A-Za-z0-9_-]{43}$"
# Order references: "TG-" + 8 characters of Crockford's base 32 (no I, L, O, U).
ORDER_REFERENCE_PATTERN = r"^TG-[0-9A-HJKMNP-TV-Z]{8}$"

ConfirmationIdIn = Annotated[
    str,
    StringConstraints(pattern=CONFIRMATION_ID_PATTERN),
    Field(description="The confirmation_id returned by POST /api/orders/preview"),
]
ReasonIn = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=200),
    AfterValidator(reject_control_characters),
]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PreviewOrderIn(_Strict):
    """Check the cart and get a confirmation id for exactly this order.

    ``max_total`` is a spending limit for THIS order only (e.g. the user said
    "under ₹300"). It can only make the limit stricter: the order must fit
    both it and the budget (D-054). It is stored with the confirmation, so
    ``place_order`` enforces it again.
    """

    max_total: BudgetIn | None = Field(default=None, examples=[300])


class ConfirmHighValueIn(_Strict):
    """The SECOND confirmation of an order above ₹2,000.

    ``total`` must repeat the exact payable total of the preview, in rupees,
    so the user approves the amount, not just "yes".
    """

    confirmation_id: ConfirmationIdIn
    total: BudgetIn = Field(examples=[2457.5])


class PlaceOrderIn(_Strict):
    confirmation_id: ConfirmationIdIn


class CancelOrderIn(_Strict):
    reason: ReasonIn | None = Field(default=None, examples=["Ordered by mistake"])


# --- responses ---------------------------------------------------------------


class SpendingLimitOut(BaseModel):
    budget: float | None = Field(description="Rupees: the budget that applies to this cart")
    budget_source: Literal["profile_default_budget", "order_budget_authorization"] | None
    request_max_total: float | None = Field(description="The max_total sent with the preview")
    effective_limit: float | None = Field(description="The stricter of the two (null: none)")
    within_limit: bool


class DeliveryAddressOut(BaseModel):
    text: str
    city: City
    location_source: Literal["user_provided", "city_reference"]


class OrderPreviewOut(BaseModel):
    confirmation_id: str = Field(
        description="Shown ONCE. Pass it to POST /api/orders to place exactly this order. "
        "Only its SHA-256 is stored."
    )
    stage: ConfirmationStage
    expires_at: datetime = Field(description="IST")
    expires_in_seconds: int
    requires_high_value_confirmation: bool = Field(
        description="Total above ₹2,000: POST /api/orders/confirm-high-value first"
    )
    high_value_threshold: float = 2000.0
    cart: CartOut = Field(description="The cart as checked for this preview")
    delivery_address: DeliveryAddressOut
    spending_limit: SpendingLimitOut
    next_step: str


class ConfirmationOut(BaseModel):
    """The state of a confirmation after the second (high-value) approval."""

    stage: ConfirmationStage
    total: float
    total_paise: int
    expires_at: datetime = Field(description="IST")
    high_value_confirmed_at: datetime | None = Field(description="IST")
    next_step: str


class OrderItemOut(BaseModel):
    line_number: int
    dish_id: str
    name: str
    unit_price: float
    unit_price_paise: int
    quantity: int
    line_total: float
    line_total_paise: int
    veg_type: VegType | None
    jain_friendly: bool | None
    allergen_status: AllergenStatus
    allergens: list[str] | None = Field(description="null = not declared (never 'none')")


class OrderPricingOut(BaseModel):
    currency: Literal["INR"] = "INR"
    subtotal: float
    subtotal_paise: int
    taxes: float
    taxes_paise: int
    delivery_fee: float
    delivery_fee_paise: int
    total: float
    total_paise: int


class OrderDeliveryOut(BaseModel):
    address_text: str
    city: City
    location_source: Literal["user_provided", "city_reference"]
    distance_km: float
    prep_minutes: int
    travel_minutes: int
    eta_minutes: int
    estimated_delivery_at: datetime = Field(description="IST")


class OrderEventOut(BaseModel):
    status: OrderStatus
    label: str
    source: OrderEventSource
    note: str | None
    occurred_at: datetime = Field(description="IST")


class NextStatusOut(BaseModel):
    status: OrderStatus
    label: str
    expected_at: datetime = Field(description="IST")


class OrderRestaurantOut(BaseModel):
    id: str
    name: str


class OrderOut(BaseModel):
    id: uuid.UUID
    reference: str = Field(description="Use in /api/orders/{reference}")
    status: OrderStatus
    status_label: str
    is_terminal: bool
    restaurant: OrderRestaurantOut
    items: list[OrderItemOut]
    item_count: int
    pricing: OrderPricingOut
    is_high_value: bool
    delivery: OrderDeliveryOut
    placed_at: datetime = Field(description="IST")
    delivered_at: datetime | None = Field(description="IST")
    cancelled_at: datetime | None = Field(description="IST")
    cancellation_reason: str | None
    can_cancel: bool
    cancellable_until: datetime | None = Field(description="IST")
    next_status: NextStatusOut | None
    timeline: list[OrderEventOut]
    evaluated_at: datetime = Field(description="IST")


class OrderSummaryOut(BaseModel):
    reference: str
    status: OrderStatus
    status_label: str
    restaurant: OrderRestaurantOut
    item_count: int
    total: float
    total_paise: int
    placed_at: datetime = Field(description="IST")
    estimated_delivery_at: datetime = Field(description="IST")


class OrderListOut(BaseModel):
    orders: list[OrderSummaryOut]
    next_offset: int | None

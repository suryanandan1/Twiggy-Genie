"""Request and response models of the cart endpoints (/api/cart).

Requests are strict: an unknown field is a 422, so a body cannot smuggle in
``user_id``, ``price``, ``budget`` or ``allow_over_budget``. Prices, budget
and the user always come from the server.
"""

import uuid
from datetime import datetime
from typing import Annotated, Literal, Self

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

from app.domain.dietary import Diet, VegType
from app.models.cart import MAX_ITEM_QUANTITY
from app.models.enums import AllergenStatus
from app.schemas.catalog import RestaurantBrief
from app.schemas.fields import BudgetIn

ID_PATTERN = r"^[A-Za-z0-9_-]{1,10}$"


def _upper(value: str) -> str:
    return value.upper()


# Official dish ids look like "D0001"; "d0001" is accepted and normalised.
DishIdIn = Annotated[str, Field(pattern=ID_PATTERN, examples=["D0001"]), AfterValidator(_upper)]
QuantityIn = Annotated[int, Field(ge=1, le=MAX_ITEM_QUANTITY, strict=True)]
DeltaIn = Annotated[int, Field(ge=-MAX_ITEM_QUANTITY, le=MAX_ITEM_QUANTITY, strict=True)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AddCartItemIn(_Strict):
    """Add a dish. If it is already in the cart, its quantity goes up."""

    dish_id: DishIdIn
    quantity: QuantityIn = 1


class UpdateCartItemIn(_Strict):
    """Change one line. Send exactly one of:

    - ``quantity``: set an exact quantity (1-50);
    - ``delta``: add or remove portions (e.g. +1, -2). Reaching 0 removes the line;
    - ``dish_id`` (optionally with ``quantity``): replace the dish, atomically.
      The new dish is fully checked first; if it is refused, nothing changes.
    """

    quantity: QuantityIn | None = None
    delta: DeltaIn | None = None
    dish_id: DishIdIn | None = None

    @model_validator(mode="after")
    def _one_change(self) -> Self:
        if self.delta is not None and (self.quantity is not None or self.dish_id is not None):
            raise ValueError("send delta alone, not with quantity or dish_id")
        if self.delta is None and self.quantity is None and self.dish_id is None:
            raise ValueError("send quantity, delta or dish_id")
        if self.delta == 0:
            raise ValueError("delta must not be 0")
        return self


class BudgetAuthorizationIn(_Strict):
    """An explicit authorization to spend up to ``max_total`` rupees (payable
    total) on THIS cart, instead of the profile's default budget (D-053).

    Send it only when the user has clearly agreed to that amount. It expires,
    ends when the cart is cleared or checked out, and never raises a spending
    limit given for a single preview (``max_total`` of POST /api/orders/preview).
    """

    max_total: BudgetIn = Field(examples=[2500])


# --- responses ---------------------------------------------------------------

IssueCode = Literal[
    "restaurant_closed",
    "dish_unavailable",
    "diet_not_allowed",
    "allergen_not_allowed",
    "outside_delivery_city",
    "delivery_address_required",
    "budget_exceeded",
]


class CartIssue(BaseModel):
    """Something that would stop this cart from being ordered right now.
    The cart is re-checked on every read: a restaurant may close, a dish may
    run out, and the profile (allergens, budget) may change."""

    code: IssueCode
    message: str
    item_id: int | None = None
    dish_id: str | None = None


class CartItemOut(BaseModel):
    id: int = Field(description="Use in PATCH/DELETE /api/cart/items/{item_id}")
    dish_id: str
    name: str
    unit_price: float = Field(description="Rupees, the current dataset price")
    unit_price_paise: int
    quantity: int
    line_total: float
    line_total_paise: int
    veg_type: VegType | None
    jain_friendly: bool | None
    suitable_diets: list[Diet]
    spice_level: int
    allergens: list[str] | None = Field(description="null = not declared (never 'none')")
    allergen_status: AllergenStatus
    prep_minutes: int
    is_available: bool
    issues: list[str] = Field(description="Codes of this line's problems, if any")


class FeePolicyOut(BaseModel):
    tax: str
    delivery: str
    tax_rate_percent: float
    delivery_distance_km: float | None


class CartPricingOut(BaseModel):
    currency: Literal["INR"] = "INR"
    subtotal: float
    subtotal_paise: int
    taxes: float
    taxes_paise: int
    delivery_fee: float
    delivery_fee_paise: int
    total: float = Field(description="The payable total: what budgets are compared with")
    total_paise: int
    fee_policy: FeePolicyOut


class CartBudgetOut(BaseModel):
    limit: float | None = Field(description="Rupees; null = no budget set")
    limit_paise: int | None
    source: Literal["profile_default_budget", "order_budget_authorization"] | None = Field(
        description="order_budget_authorization: an explicit amount you authorized for this "
        "cart (PUT /api/cart/budget-authorization); it replaces the default budget"
    )
    remaining: float | None
    within_budget: bool | None
    authorization_expires_at: datetime | None = Field(
        default=None, description="IST; when the authorization ends (null: none active)"
    )


class CartEtaOut(BaseModel):
    prep_minutes: int
    travel_minutes: int
    distance_km: float
    eta_minutes: int
    estimated_delivery_at: datetime = Field(description="IST")
    speed_kmh: float
    portions_per_batch: int


class CartOut(BaseModel):
    id: uuid.UUID
    version: int = Field(description="Goes up by 1 on every successful change")
    status: Literal["active"] = "active"
    restaurant: RestaurantBrief | None
    items: list[CartItemOut]
    line_count: int
    item_count: int = Field(description="Total portions")
    pricing: CartPricingOut
    budget: CartBudgetOut
    eta: CartEtaOut | None
    requires_high_value_confirmation: bool = Field(
        description="Total above ₹2,000: placing the order needs a second confirmation"
    )
    issues: list[CartIssue]
    ready_for_checkout: bool = Field(description="Has items and no issues")
    evaluated_at: datetime = Field(description="IST")

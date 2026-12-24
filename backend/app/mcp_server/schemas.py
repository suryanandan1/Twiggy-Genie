"""The arguments of each MCP tool.

Every model is strict (``extra="forbid"``). An unknown argument is refused,
never ignored: a misspelt ``exclude_alergens`` must not silently search
without the allergy filter, and there is no way to pass a ``user_id``, a
price or ``skip_confirmation``.

The field types come from app/schemas, so "peanuts", "Gurugram" or a budget
mean exactly the same as in the REST API. ``WithJsonSchema`` only changes how
a type is DESCRIBED to the client (short, no nested definitions).
"""

from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
    WithJsonSchema,
)

from app.core.errors import AppError, field_error_details
from app.domain.dietary import Allergen, Diet, VegType
from app.schemas.cart import ID_PATTERN, AddCartItemIn, UpdateCartItemIn
from app.schemas.catalog import DishSort, RestaurantSort
from app.schemas.fields import (
    MAX_ALLERGENS,
    MAX_BUDGET_RUPEES,
    AllergensIn,
    BudgetIn,
    CityIn,
    DietIn,
)
from app.schemas.order import CancelOrderIn, ConfirmHighValueIn, PlaceOrderIn, PreviewOrderIn


def _one_of(values: type[Diet] | type[VegType]) -> WithJsonSchema:
    return WithJsonSchema({"type": "string", "enum": [v.value for v in values]})


DietArg = Annotated[DietIn, _one_of(Diet)]
VegTypeArg = Annotated[VegType, _one_of(VegType)]
CityArg = Annotated[
    CityIn,
    WithJsonSchema({"type": "string", "examples": ["Bengaluru", "Delhi", "Gurugram"]}),
]
RupeesArg = Annotated[
    BudgetIn,
    WithJsonSchema({"type": "number", "exclusiveMinimum": 0, "maximum": MAX_BUDGET_RUPEES}),
]
AllergensArg = Annotated[
    AllergensIn,
    WithJsonSchema(
        {
            "type": "array",
            "items": {"type": "string"},
            "maxItems": MAX_ALLERGENS,
            "examples": [["peanuts", "dairy"]],
        }
    ),
]
RatingArg = Annotated[float, Field(ge=0, le=5)]
SpiceArg = Annotated[int, Field(ge=0, le=5)]
ItemIdArg = Annotated[int, Field(ge=1, le=2_147_483_647, strict=True)]
OrderReferenceArg = Annotated[str, StringConstraints(min_length=1, max_length=20)]
IdempotencyKeyArg = Annotated[str, StringConstraints(min_length=1, max_length=100)]

_KEY_HELP = (
    "Optional. A new random id (e.g. a UUID) for this one change. If the reply is lost, repeat "
    "the call with the SAME key: it returns the first result instead of acting twice."
)


class InvalidArgumentsError(AppError):
    status_code = 422
    code = "validation_error"


def parse[M: BaseModel](model: type[M], values: dict[str, Any]) -> M:
    """Validate a caller's values, or raise a readable error about THEM.

    Only this function turns a Pydantic error into "your arguments are
    invalid". A ValidationError from anywhere else is our bug, and is
    reported as an internal error.
    """
    try:
        return model.model_validate(values)
    except ValidationError as exc:
        details = field_error_details(exc.errors())  # field and reason, never the value
        for detail in details:
            if detail["field"] == "q":  # the catalogue's name for "query"
                detail["field"] = "query"
        raise InvalidArgumentsError(
            "The arguments are invalid. Check the details and try again.", details=details
        ) from None


class _Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NoArgs(_Args):
    pass


class _DishFilters(_Args):
    """Filters on one dish. All of them must hold for the SAME dish."""

    query: str | None = Field(
        default=None, max_length=100, description="Words to find in names, e.g. 'masala dosa'"
    )
    diet: DietArg | None = Field(
        default=None,
        description="Only dishes this diet allows. The user's saved diet always applies too; "
        "the stricter one wins.",
    )
    jain_only: bool = Field(default=False, description="Only Jain-friendly dishes")
    veg_type: VegTypeArg | None = Field(default=None, description="Exactly this kind of dish")
    exclude_allergens: AllergensArg = Field(
        default_factory=list,
        description="Extra allergens to avoid, ADDED to the ones in the user's profile. Tracked: "
        + ", ".join(a.value for a in Allergen)
        + ". Everyday words such as 'peanuts' or 'milk' work.",
    )
    max_price: RupeesArg | None = Field(
        default=None,
        description="Highest price of one portion, in rupees. Above the user's saved budget, the "
        "budget is used. Taxes and delivery come on top: see view_cart.",
    )
    min_dish_rating: RatingArg | None = None
    min_spice: SpiceArg | None = Field(default=None, description="0 (mild) to 5 (very hot)")
    max_spice: SpiceArg | None = Field(default=None, description="0 (mild) to 5 (very hot)")
    max_eta_minutes: int | None = Field(
        default=None, ge=1, le=600, description="Delivered within this many minutes"
    )
    offset: int = Field(default=0, ge=0, le=10_000, description="next_offset of the last page")


class SearchRestaurantsArgs(_DishFilters):
    cuisine: str | None = Field(
        default=None, min_length=1, max_length=50, description="e.g. 'South Indian'"
    )
    city: CityArg | None = Field(
        default=None,
        description="Usually leave out: the user's saved delivery city is used, and another "
        "city is refused.",
    )
    min_restaurant_rating: RatingArg | None = None
    include_closed: bool = Field(
        default=False, description="Also restaurants that cannot take orders right now"
    )
    sort: RestaurantSort = "recommended"
    dishes_per_restaurant: int = Field(
        default=3, ge=0, le=25, description="Matching dishes shown per restaurant"
    )
    limit: int = Field(default=10, ge=1, le=50, description="Restaurants per page")


class GetMenuArgs(_DishFilters):
    restaurant_id: str = Field(pattern=ID_PATTERN, examples=["R001"])
    include_unsuitable: bool = Field(
        default=False,
        description="Also show dishes that do NOT match the user's profile or the filters, each "
        "with its reasons. They still cannot be added to the cart.",
    )
    sort: DishSort = "recommended"
    limit: int = Field(default=25, ge=1, le=100, description="Dishes per page")


class AddToCartArgs(AddCartItemIn):
    idempotency_key: IdempotencyKeyArg | None = Field(default=None, description=_KEY_HELP)


class UpdateCartItemArgs(UpdateCartItemIn):
    item_id: ItemIdArg = Field(description="The line's id, from view_cart (not the dish id)")
    dish_id: Annotated[str, Field(pattern=ID_PATTERN)] | None = Field(
        default=None, description="Replace the line's dish with this NEW dish, e.g. D0002"
    )
    idempotency_key: IdempotencyKeyArg | None = Field(default=None, description=_KEY_HELP)


class RemoveCartItemArgs(_Args):
    item_id: ItemIdArg = Field(description="The line's id, from view_cart (not the dish id)")


class PreviewOrderArgs(PreviewOrderIn):
    max_total: RupeesArg | None = Field(
        default=None,
        description="Set it when the user named a limit for this order ('under ₹300'): the full "
        "total, with taxes and delivery, must fit. It can only lower the user's budget.",
    )


class ConfirmHighValueArgs(ConfirmHighValueIn):
    total: RupeesArg = Field(
        description="The exact total of the preview, which the user has just approved again"
    )


class PlaceOrderArgs(PlaceOrderIn):
    idempotency_key: IdempotencyKeyArg | None = Field(default=None, description=_KEY_HELP)


class TrackOrderArgs(_Args):
    order_reference: OrderReferenceArg = Field(
        description="The order's reference, e.g. TG-7KQ29XMB (from place_order or list_orders)"
    )


class CancelOrderArgs(CancelOrderIn):
    order_reference: OrderReferenceArg = Field(description="The order's reference, TG-XXXXXXXX")
    idempotency_key: IdempotencyKeyArg | None = Field(default=None, description=_KEY_HELP)


class ListOrdersArgs(_Args):
    limit: int = Field(default=10, ge=1, le=50)
    offset: int = Field(default=0, ge=0, le=100_000)

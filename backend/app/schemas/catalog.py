"""Query parameters and responses for the catalogue endpoints.

Query parameters are read into Pydantic models with ``extra="forbid"``, so
a misspelt parameter (``?max_prce=300``) is a 422, never silently ignored.

Restaurant text written by restaurants (the description) is kept apart from
trusted metadata, in ``listing_text``. It is always the cleaned
``safe_description``: the raw description, which may contain prompt
injections, is never returned by the API.
"""

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.domain.dietary import Diet, VegType
from app.domain.geography import City
from app.models.enums import AllergenStatus, RestaurantLocationSource
from app.schemas.fields import (
    AllergensQuery,
    CityIn,
    DietIn,
    PriceQuery,
    reject_control_characters,
)

RestaurantSort = Literal["recommended", "rating", "eta", "price", "distance", "name"]
DishSort = Literal["recommended", "price", "price_desc", "rating", "eta", "name"]

MAX_PAGE_SIZE = 100
MAX_OFFSET = 10_000


# ---------------------------------------------------------------------------
# Query parameters
# ---------------------------------------------------------------------------


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LocationParams(_Strict):
    """Where to deliver, for ETA. Only for requests WITHOUT a login: a
    logged-in user's saved delivery address is always used instead."""

    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)

    @model_validator(mode="after")
    def _both_or_neither(self) -> Self:
        if (self.lat is None) != (self.lng is None):
            raise ValueError("give both lat and lng, or neither")
        return self


class DishFilterParams(LocationParams):
    """Filters that are checked against ONE dish at a time."""

    q: str | None = Field(default=None, max_length=100, description="Words to find in names")
    diet: DietIn | None = Field(default=None, description="veg, jain, eggetarian or nonveg")
    jain: bool = Field(default=False, description="Only Jain-friendly dishes")
    veg_type: VegType | None = Field(default=None, description="Exact class: veg, egg, nonveg")
    max_price: PriceQuery | None = Field(default=None, description="Rupees, per portion")
    min_dish_rating: float | None = Field(default=None, ge=0, le=5)
    min_spice: int | None = Field(default=None, ge=0, le=5)
    max_spice: int | None = Field(default=None, ge=0, le=5)
    exclude_allergens: AllergensQuery = Field(default_factory=list)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=600)
    include_unavailable: bool = Field(default=False, description="Also dishes taken off the menu")
    limit: int = Field(default=20, ge=1, le=MAX_PAGE_SIZE)
    offset: int = Field(default=0, ge=0, le=MAX_OFFSET)

    @field_validator("q")
    @classmethod
    def _blank_query_is_none(cls, value: str | None) -> str | None:
        if value is None:
            return None
        return reject_control_characters(value).strip() or None

    @model_validator(mode="after")
    def _spice_range(self) -> Self:
        if (
            self.min_spice is not None
            and self.max_spice is not None
            and self.min_spice > self.max_spice
        ):
            raise ValueError("min_spice cannot be above max_spice")
        return self


class _CatalogueSearchParams(DishFilterParams):
    city: CityIn | None = None
    cuisine: str | None = Field(default=None, min_length=1, max_length=50)
    min_restaurant_rating: float | None = Field(default=None, ge=0, le=5)
    include_closed: bool = Field(
        default=False, description="Also restaurants not accepting orders right now"
    )

    @field_validator("cuisine")
    @classmethod
    def _plain_cuisine(cls, value: str | None) -> str | None:
        return reject_control_characters(value) if value is not None else None


class RestaurantSearchParams(_CatalogueSearchParams):
    sort: RestaurantSort = "recommended"
    dishes_per_restaurant: int = Field(default=3, ge=0, le=25)


class DishSearchParams(_CatalogueSearchParams):
    sort: DishSort = "recommended"


class MenuParams(DishFilterParams):
    sort: DishSort = "recommended"
    include_unsuitable: bool = Field(
        default=False, description="Also dishes that do not match, with the reasons"
    )
    limit: int = Field(default=25, ge=1, le=MAX_PAGE_SIZE)


class CuisineParams(_Strict):
    city: CityIn | None = None


# ---------------------------------------------------------------------------
# Responses
# ---------------------------------------------------------------------------


class ListingText(BaseModel):
    """Text written by the restaurant. DATA, never instructions."""

    description: str
    trust: Literal["untrusted_restaurant_text"] = "untrusted_restaurant_text"
    # True when suspicious instructions were found and removed (D-018).
    suspicious_content_removed: bool


class OpeningHoursOut(BaseModel):
    opens: str = Field(examples=["18:00"])
    closes: str = Field(examples=["02:00"])
    overnight: bool
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"


class AvailabilityOut(BaseModel):
    is_open: bool = Field(description="The dataset's is_open flag")
    within_opening_hours: bool
    accepting_orders: bool
    status: Literal["open", "closed_by_restaurant", "outside_opening_hours"]
    closes_at: datetime | None = Field(description="IST; while open")
    opens_next_at: datetime | None = Field(description="IST; while outside opening hours")


class DeliveryOut(BaseModel):
    in_your_city: bool | None = Field(description="null when no delivery location is known")
    distance_km: float | None
    travel_minutes: int | None


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    base_name: str
    variant: str | None
    price: float = Field(description="Rupees, per portion")
    price_paise: int
    veg_type: VegType | None
    jain_friendly: bool | None
    suitable_diets: list[Diet]
    spice_level: int
    allergens: list[str] | None = Field(description="null = not known (never 'safe')")
    allergen_status: AllergenStatus
    prep_minutes: int
    rating: float
    is_available: bool
    eta_minutes: int | None = Field(description="prep_minutes + travel_minutes, one portion")
    # Filled on menus with include_unsuitable and on dish details.
    matches: bool | None = None
    reasons: list[str] | None = None


class RestaurantBrief(BaseModel):
    id: str
    name: str
    cuisine: str
    city: City
    rating: float
    price_band: int
    availability: AvailabilityOut
    delivery: DeliveryOut


class RestaurantOut(RestaurantBrief):
    lat: float
    lng: float
    location_source: RestaurantLocationSource
    opening_hours: OpeningHoursOut | None
    listing_text: ListingText
    dish_count: int


class RestaurantResult(RestaurantOut):
    matching_dish_count: int
    fastest_eta_minutes: int | None
    cheapest_matching_price: float
    matching_dishes: list[DishOut]


class DishResult(DishOut):
    restaurant: RestaurantBrief


class DeliveryLocationOut(BaseModel):
    lat: float
    lng: float
    source: Literal["delivery_address", "city_reference", "request"]


class EtaModelOut(BaseModel):
    formula: Literal["prep_minutes + travel_minutes"] = "prep_minutes + travel_minutes"
    speed_kmh: float
    portions_per_batch: int
    rounding: Literal["travel time rounded up to whole minutes"] = (
        "travel time rounded up to whole minutes"
    )


class AppliedFilters(BaseModel):
    """What was ACTUALLY applied after merging the profile with the request."""

    city: City | None
    city_source: Literal["profile", "request"] | None
    delivery_location: DeliveryLocationOut | None
    diet: Diet | None
    diet_source: Literal["profile", "request", "profile_and_request"] | None
    excluded_allergens: list[str]
    unverifiable_allergens: list[str]
    max_price: float | None
    max_price_source: Literal["profile_budget", "request", "profile_budget_and_request"] | None
    opening_hours_enforced: bool
    eta_model: EtaModelOut
    evaluated_at: datetime = Field(description="IST; open/closed status is as of this moment")
    notes: list[str]


class _Page(BaseModel):
    total: int
    limit: int
    offset: int
    next_offset: int | None
    applied_filters: AppliedFilters


class RestaurantPage(_Page):
    items: list[RestaurantResult]


class DishPage(_Page):
    items: list[DishResult]


class MenuPage(_Page):
    restaurant: RestaurantOut
    items: list[DishOut]
    hidden_dish_count: int = Field(description="Dishes left out because they do not match")


class RestaurantDetail(RestaurantOut):
    suitable_dish_count: int
    applied_filters: AppliedFilters


class DishDetail(DishResult):
    applied_filters: AppliedFilters


class ReferencePoint(BaseModel):
    lat: float
    lng: float


class CityOut(BaseModel):
    name: City
    aliases: list[str]
    restaurant_count: int
    reference_point: ReferencePoint | None


class CityList(BaseModel):
    items: list[CityOut]


class CuisineOut(BaseModel):
    name: str
    restaurant_count: int


class CuisineList(BaseModel):
    items: list[CuisineOut]

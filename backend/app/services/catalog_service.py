"""Catalogue: restaurant and dish discovery, menus, availability and ETA.

How a search works (``search_restaurants`` / ``search_dishes``):

1. **Context** (``resolve_context``): merge the logged-in user's profile with
   the request. A request can make the rules STRICTER, never weaker:
   - diet: the stricter of profile and request (jain < veg < eggetarian <
     nonveg). Asking for "nonveg" on a veg profile still gives veg;
   - allergens: profile allergens PLUS requested ones;
   - max price: the lower of the request and the profile's default budget;
   - city: a logged-in user's city; asking for another city is refused;
   - delivery location: the saved address (logged in), the request's lat/lng
     (anonymous, must be inside the city) or the city's reference point.
2. **Candidates**: one SQL query loads the city's dishes with their
   restaurant and allergens (cuisine and restaurant rating filtered in SQL).
3. **One dish at a time**: ``dish_rejection_reasons`` checks diet,
   allergens, price, spice, rating, ETA, availability and the search words
   against the SAME dish (app/domain/dish_filter.py).
4. **Restaurant status**: ``accepting_orders`` = the dataset's ``is_open``
   AND (inside opening hours in Asia/Kolkata, when enforced).
5. **Sort and page**: every sort ends with the id, so the order is total and
   stable, and ``offset``/``limit`` pages never overlap or skip.

The catalogue is small (3,000 dishes), so ETA and matching run in Python
after one SQL query. A much larger catalogue would push distance into the
database (e.g. PostGIS); the rules would stay in dish_filter.py.

Direct lookups (``get_restaurant``, ``get_menu``, ``get_dish``) never hide a
restaurant from another city: evaluators call get_menu("R001") with any
user. They mark ``in_your_city: false`` and give no ETA instead.
"""

import logging
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Literal

from sqlalchemy import func, select
from sqlalchemy.orm import Session, contains_eager, selectinload

from app.core.config import Settings
from app.core.errors import AppError
from app.domain.dietary import Diet, normalize_allergens, suitable_diets
from app.domain.dish_filter import (
    DishCriteria,
    dish_rejection_reasons,
    search_tokens,
    text_matches,
)
from app.domain.eta import Coordinates, EtaModel, InvalidCoordinatesError, dish_eta_minutes
from app.domain.geography import CITY_ALIASES, CITY_RADIUS_KM, City, haversine_km
from app.domain.money import decimal_rupees_to_paise, paise_to_rupees
from app.domain.opening_hours import OpeningHours, hours_status
from app.models import Dish, Restaurant, User
from app.models.enums import AddressLocationSource
from app.schemas.catalog import (
    AppliedFilters,
    AvailabilityOut,
    CityList,
    CityOut,
    CuisineList,
    CuisineOut,
    DeliveryLocationOut,
    DeliveryOut,
    DishDetail,
    DishFilterParams,
    DishOut,
    DishPage,
    DishResult,
    DishSearchParams,
    EtaModelOut,
    ListingText,
    LocationParams,
    MenuPage,
    MenuParams,
    OpeningHoursOut,
    ReferencePoint,
    RestaurantBrief,
    RestaurantDetail,
    RestaurantOut,
    RestaurantPage,
    RestaurantResult,
    RestaurantSearchParams,
)
from app.services import profile_service
from app.utils.time import to_ist

logger = logging.getLogger(__name__)

# Fewer allowed dishes = stricter. Every jain dish is veg, every veg dish is
# eggetarian, and nonveg allows everything, so this is a strict order.
DIET_STRICTNESS = {Diet.JAIN: 0, Diet.VEG: 1, Diet.EGGETARIAN: 2, Diet.NONVEG: 3}
_INF = float("inf")


# ---------------------------------------------------------------------------
# Errors
# ---------------------------------------------------------------------------


class CatalogRequestError(AppError):
    status_code = 422


def _request_error(code: str, message: str, field: str) -> CatalogRequestError:
    return CatalogRequestError(
        message, code=code, details=[{"field": field, "message": message, "type": code}]
    )


class RestaurantNotFoundError(AppError):
    status_code = 404
    code = "restaurant_not_found"

    def __init__(self) -> None:
        super().__init__("No restaurant has this id.")


class DishNotFoundError(AppError):
    status_code = 404
    code = "dish_not_found"

    def __init__(self) -> None:
        super().__init__("No dish has this id.")


class RestaurantClosedError(AppError):
    """For the ordering phase: a closed restaurant must not take orders."""

    status_code = 409
    code = "restaurant_closed"


# ---------------------------------------------------------------------------
# Context: profile + request, merged so the request can only be stricter
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Origin:
    coords: Coordinates
    source: Literal["delivery_address", "city_reference", "request"]
    city: City


@dataclass
class SearchContext:
    city: City | None
    city_source: Literal["profile", "request"] | None
    origin: Origin | None
    criteria: DishCriteria
    diet_source: Literal["profile", "request", "profile_and_request"] | None
    max_price_source: Literal["profile_budget", "request", "profile_budget_and_request"] | None
    notes: list[str]
    now: datetime
    eta: EtaModel
    enforce_hours: bool

    def applied(self) -> AppliedFilters:
        criteria = self.criteria
        return AppliedFilters(
            city=self.city,
            city_source=self.city_source,
            delivery_location=(
                DeliveryLocationOut(
                    lat=self.origin.coords.lat,
                    lng=self.origin.coords.lng,
                    source=self.origin.source,
                )
                if self.origin
                else None
            ),
            diet=criteria.diet,
            diet_source=self.diet_source,
            excluded_allergens=sorted(a.value for a in criteria.excluded_allergens),
            unverifiable_allergens=sorted(criteria.unverifiable_allergens),
            max_price=(
                paise_to_rupees(criteria.max_price_paise)
                if criteria.max_price_paise is not None
                else None
            ),
            max_price_source=self.max_price_source,
            opening_hours_enforced=self.enforce_hours,
            eta_model=EtaModelOut(
                speed_kmh=self.eta.speed_kmh, portions_per_batch=self.eta.portions_per_batch
            ),
            evaluated_at=to_ist(self.now),
            notes=self.notes,
        )


def eta_model(settings: Settings) -> EtaModel:
    return EtaModel(
        speed_kmh=settings.delivery_speed_kmh, portions_per_batch=settings.eta_portions_per_batch
    )


def _reference_point(session: Session, city: City) -> Coordinates | None:
    try:
        lat, lng = profile_service.city_reference_point(session, city)
    except AppError:  # no restaurants there (yet): no reference point
        return None
    return Coordinates(lat, lng)


def _resolve_location(
    session: Session,
    user: User | None,
    params: LocationParams,
    city_param: City | None,
    *,
    scope_to_city: bool,
    restaurant_city: City | None,
) -> tuple[City | None, Literal["profile", "request"] | None, Origin | None]:
    profile = user.profile if user else None
    if user is not None and params.lat is not None:
        raise _request_error(
            "location_from_profile",
            "Logged-in requests use your saved delivery address. "
            "Change it with PATCH /api/profile.",
            "lat",
        )
    if profile is not None and profile.city is not None:
        if scope_to_city and city_param is not None and city_param != profile.city:
            raise _request_error(
                "city_not_your_delivery_city",
                f"Your deliveries go to {profile.city}. Change the city in your profile "
                f"to search {city_param}.",
                "city",
            )
        address = profile_service.default_address(user) if user else None
        origin = None
        if address is not None:
            source: Literal["delivery_address", "city_reference"] = (
                "delivery_address"
                if address.location_source is AddressLocationSource.USER_PROVIDED
                else "city_reference"
            )
            origin = Origin(Coordinates(address.lat, address.lng), source, address.city)
        return profile.city, "profile", origin

    city = city_param
    target = city or restaurant_city
    if params.lat is not None and params.lng is not None:
        if target is None:
            raise _request_error("location_needs_city", "Give a city with lat and lng.", "city")
        coords = Coordinates(params.lat, params.lng)
        reference = _reference_point(session, target)
        if reference is not None and (
            haversine_km(coords.lat, coords.lng, reference.lat, reference.lng) > CITY_RADIUS_KM
        ):
            raise _request_error(
                "location_outside_city",
                f"This location is more than {CITY_RADIUS_KM:g} km from {target}.",
                "lat",
            )
        return city, ("request" if city else None), Origin(coords, "request", target)
    reference = _reference_point(session, target) if target else None
    origin = Origin(reference, "city_reference", target) if reference and target else None
    return city, ("request" if city else None), origin


def resolve_context(
    session: Session,
    user: User | None,
    params: DishFilterParams,
    settings: Settings,
    now: datetime,
    *,
    city_param: City | None = None,
    scope_to_city: bool = True,
    restaurant_city: City | None = None,
) -> SearchContext:
    """Merge the user's profile with the request (the request can only add rules)."""
    notes: list[str] = []
    profile = user.profile if user else None
    city, city_source, origin = _resolve_location(
        session,
        user,
        params,
        city_param,
        scope_to_city=scope_to_city,
        restaurant_city=restaurant_city,
    )

    # Diet: the strictest of profile and request.
    profile_diet = profile.diet if profile else None
    requested = [d for d in (params.diet, Diet.JAIN if params.jain else None) if d is not None]
    candidates = ([profile_diet] if profile_diet else []) + requested
    diet = min(candidates, key=DIET_STRICTNESS.__getitem__) if candidates else None
    diet_source: Literal["profile", "request", "profile_and_request"] | None = None
    if profile_diet and requested:
        diet_source = "profile_and_request"
        for wish in requested:
            if DIET_STRICTNESS[wish] > DIET_STRICTNESS[profile_diet]:
                notes.append(
                    f"Your profile diet ({profile_diet}) was kept: the requested '{wish}' "
                    "would allow dishes it does not."
                )
    elif profile_diet:
        diet_source = "profile"
    elif requested:
        diet_source = "request"

    # Allergens: profile + request, never fewer.
    requested_allergens = normalize_allergens(params.exclude_allergens)
    excluded = frozenset(profile.allergens if profile else ()) | requested_allergens.canonical
    unverifiable = (
        frozenset(profile.untracked_allergens if profile else ()) | requested_allergens.unsupported
    )
    if unverifiable:
        words = ", ".join(sorted(unverifiable))
        notes.append(
            f"The menu data does not track {words}, so no dish can be confirmed free of "
            "it and none is shown as suitable (policy P12)."
        )

    # Max price per portion: the lower of request and default budget.
    budget = profile.default_budget_paise if profile else None
    wanted = decimal_rupees_to_paise(params.max_price) if params.max_price is not None else None
    max_price_source: Literal["profile_budget", "request", "profile_budget_and_request"] | None = (
        None
    )
    max_price = None
    if budget is not None and wanted is not None:
        max_price, max_price_source = min(budget, wanted), "profile_budget_and_request"
        if wanted > budget:
            notes.append(
                f"The requested maximum price (₹{paise_to_rupees(wanted):g}) is above your "
                f"default budget (₹{paise_to_rupees(budget):g}); your budget was used."
            )
    elif budget is not None:
        max_price, max_price_source = budget, "profile_budget"
    elif wanted is not None:
        max_price, max_price_source = wanted, "request"

    tokens = search_tokens(params.q)
    if params.q and not tokens:
        notes.append("The search words were too general and were ignored.")

    criteria = DishCriteria(
        diet=diet,
        veg_types=frozenset({params.veg_type}) if params.veg_type else None,
        excluded_allergens=excluded,
        unverifiable_allergens=unverifiable,
        max_price_paise=max_price,
        min_dish_rating=params.min_dish_rating,
        min_spice=params.min_spice,
        max_spice=params.max_spice,
        max_eta_minutes=params.max_eta_minutes,
        name_tokens=tokens,
        include_unavailable=params.include_unavailable,
    )
    return SearchContext(
        city=city,
        city_source=city_source,
        origin=origin,
        criteria=criteria,
        diet_source=diet_source,
        max_price_source=max_price_source,
        notes=notes,
        now=now,
        eta=eta_model(settings),
        enforce_hours=settings.enforce_opening_hours,
    )


def _require_location(ctx: SearchContext, needed: bool) -> None:
    if needed and ctx.origin is None:
        raise _request_error(
            "delivery_location_needed",
            "ETA filters and sorting need a delivery location: log in, or give a city "
            "(and optionally lat and lng).",
            "max_eta_minutes",
        )


# ---------------------------------------------------------------------------
# Restaurant status and delivery
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RestaurantView:
    restaurant: Restaurant
    availability: AvailabilityOut
    delivery: DeliveryOut

    @property
    def travel(self) -> int | None:
        return self.delivery.travel_minutes


def restaurant_availability(
    restaurant: Restaurant, now: datetime, *, enforce_hours: bool
) -> AvailabilityOut:
    hours = (
        OpeningHours(restaurant.opens_at, restaurant.closes_at)
        if restaurant.opens_at is not None and restaurant.closes_at is not None
        else None
    )
    status = hours_status(hours, now)
    accepting = restaurant.is_open and (status.within_hours or not enforce_hours)
    if accepting:
        label: Literal["open", "closed_by_restaurant", "outside_opening_hours"] = "open"
    elif not restaurant.is_open:
        label = "closed_by_restaurant"
    else:
        label = "outside_opening_hours"
    return AvailabilityOut(
        is_open=restaurant.is_open,
        within_opening_hours=status.within_hours,
        accepting_orders=accepting,
        status=label,
        closes_at=status.closes_at,
        opens_next_at=status.opens_next_at,
    )


def closed_reason(restaurant: Restaurant, now: datetime, settings: Settings) -> str | None:
    """Why the restaurant cannot take an order now, or None if it can."""
    availability = restaurant_availability(
        restaurant, now, enforce_hours=settings.enforce_opening_hours
    )
    if availability.accepting_orders:
        return None
    if availability.status == "closed_by_restaurant":
        return f"{restaurant.name} is not accepting orders."
    opens = availability.opens_next_at
    return f"{restaurant.name} is closed now" + (
        f"; it opens at {opens:%H:%M} IST." if opens else "."
    )


def ensure_accepting_orders(restaurant: Restaurant, now: datetime, settings: Settings) -> None:
    """Raise RestaurantClosedError unless the restaurant can take an order now."""
    reason = closed_reason(restaurant, now, settings)
    if reason is not None:
        raise RestaurantClosedError(reason)


def profile_safety_criteria(user: User) -> DishCriteria:
    """The user's own safety rules only: diet, allergens and untracked
    allergens (P12). Used by the cart, where no search filter applies."""
    profile = user.profile
    if profile is None:
        return DishCriteria()
    return DishCriteria(
        diet=profile.diet,
        excluded_allergens=frozenset(profile.allergens),
        unverifiable_allergens=frozenset(profile.untracked_allergens or ()),
    )


def _delivery(restaurant: Restaurant, ctx: SearchContext) -> DeliveryOut:
    if ctx.origin is None:
        return DeliveryOut(in_your_city=None, distance_km=None, travel_minutes=None)
    in_city = restaurant.city == ctx.origin.city
    try:
        distance, travel = ctx.eta.travel(
            ctx.origin.coords, Coordinates(restaurant.lat, restaurant.lng)
        )
    except InvalidCoordinatesError:  # cannot happen with the CHECKs; fail safe anyway
        logger.warning("restaurant has invalid coordinates", extra={"restaurant_id": restaurant.id})
        return DeliveryOut(in_your_city=in_city, distance_km=None, travel_minutes=None)
    # Only restaurants in the delivery city deliver; others get no ETA.
    return DeliveryOut(
        in_your_city=in_city, distance_km=distance, travel_minutes=travel if in_city else None
    )


def restaurant_view(restaurant: Restaurant, ctx: SearchContext) -> RestaurantView:
    return RestaurantView(
        restaurant=restaurant,
        availability=restaurant_availability(restaurant, ctx.now, enforce_hours=ctx.enforce_hours),
        delivery=_delivery(restaurant, ctx),
    )


# ---------------------------------------------------------------------------
# Building responses
# ---------------------------------------------------------------------------


def _dish_eta(dish: Dish, view: RestaurantView) -> int | None:
    return dish_eta_minutes(dish.prep_minutes, view.travel) if view.travel is not None else None


def dish_out(dish: Dish, view: RestaurantView, reasons: list[str] | None = None) -> DishOut:
    allergens = dish.allergens
    return DishOut(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        base_name=dish.base_name,
        variant=dish.variant,
        price=paise_to_rupees(dish.price_paise),
        price_paise=dish.price_paise,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        suitable_diets=sorted(_suitable_diets(dish), key=DIET_STRICTNESS.__getitem__),
        spice_level=dish.spice_level,
        allergens=sorted(a.value for a in allergens) if allergens is not None else None,
        allergen_status=dish.allergen_status,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        is_available=dish.is_available,
        eta_minutes=_dish_eta(dish, view),
        matches=(not reasons) if reasons is not None else None,
        reasons=reasons,
    )


def _suitable_diets(dish: Dish) -> frozenset[Diet]:
    return suitable_diets(dish.veg_type, dish.jain_friendly)


def _brief(view: RestaurantView) -> RestaurantBrief:
    r = view.restaurant
    return RestaurantBrief(
        id=r.id,
        name=r.name,
        cuisine=r.cuisine,
        city=r.city,
        rating=r.rating,
        price_band=r.price_band,
        availability=view.availability,
        delivery=view.delivery,
    )


def _restaurant_fields(view: RestaurantView, dish_count: int) -> dict:
    r = view.restaurant
    hours = (
        OpeningHoursOut(
            opens=f"{r.opens_at:%H:%M}",
            closes=f"{r.closes_at:%H:%M}",
            overnight=r.closes_at < r.opens_at,
        )
        if r.opens_at is not None and r.closes_at is not None
        else None
    )
    return {
        **_brief(view).model_dump(),
        "lat": r.lat,
        "lng": r.lng,
        "location_source": r.location_source,
        "opening_hours": hours,
        # Never the raw description: it may contain prompt injections.
        "listing_text": ListingText(
            description=r.safe_description, suspicious_content_removed=r.injection_suspected
        ),
        "dish_count": dish_count,
    }


def _dish_counts(session: Session, restaurant_ids: list[str]) -> dict[str, int]:
    if not restaurant_ids:
        return {}
    rows = session.execute(
        select(Dish.restaurant_id, func.count())
        .where(Dish.restaurant_id.in_(restaurant_ids))
        .group_by(Dish.restaurant_id)
    ).all()
    return {row[0]: row[1] for row in rows}


# ---------------------------------------------------------------------------
# Sorting and paging
# ---------------------------------------------------------------------------


def _dish_sort_key(sort: str, dish: Dish, eta: int | None, view: RestaurantView) -> tuple:
    eta_key = eta if eta is not None else _INF
    if sort == "price":
        return (dish.price_paise, dish.id)
    if sort == "price_desc":
        return (-dish.price_paise, dish.id)
    if sort == "rating":
        return (-dish.rating, dish.id)
    if sort == "eta":
        return (eta_key, dish.id)
    if sort == "name":
        return (dish.name.lower(), dish.id)
    # recommended: orderable first, then best rated, fastest, cheapest
    return (
        not view.availability.accepting_orders,
        -dish.rating,
        eta_key,
        dish.price_paise,
        dish.id,
    )


def _page_bounds(total: int, offset: int, limit: int) -> int | None:
    return offset + limit if offset + limit < total else None


# ---------------------------------------------------------------------------
# Matching
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class Match:
    dish: Dish
    view: RestaurantView
    eta: int | None


def _known_cuisine(session: Session, cuisine: str) -> str:
    names = session.scalars(select(Restaurant.cuisine).distinct()).all()
    by_lower = {name.lower(): name for name in names}
    found = by_lower.get(" ".join(cuisine.split()).lower())
    if found is None:
        raise _request_error(
            "unknown_cuisine",
            "Unknown cuisine. Known cuisines: " + ", ".join(sorted(names)) + ".",
            "cuisine",
        )
    return found


def _find_matches(
    session: Session,
    ctx: SearchContext,
    *,
    cuisine: str | None,
    min_restaurant_rating: float | None,
    include_closed: bool,
    restaurant_names_match: bool,
) -> tuple[list[Match], int]:
    """Every (dish, restaurant) that matches, and how many restaurants were
    left out only because they are not accepting orders now.

    Search words (``q``) are looked for in the dish name and the cuisine.
    With ``restaurant_names_match`` (restaurant search), a restaurant whose
    own name or cuisine contains every word also matches as a whole: all its
    dishes that pass the other filters are listed. Dish search does not do
    this: official names such as "Dosa Co 25" (a North Indian kitchen) would
    otherwise make "dosa" return its paneer dishes.
    """
    stmt = (
        select(Dish)
        .join(Dish.restaurant)
        .options(contains_eager(Dish.restaurant), selectinload(Dish.allergen_rows))
    )
    if ctx.city is not None:
        stmt = stmt.where(Restaurant.city == ctx.city)
    if cuisine is not None:
        stmt = stmt.where(Restaurant.cuisine == _known_cuisine(session, cuisine))
    if min_restaurant_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_restaurant_rating)

    tokens = ctx.criteria.name_tokens
    without_words = replace(ctx.criteria, name_tokens=())
    views: dict[str, RestaurantView] = {}
    criteria_for: dict[str, DishCriteria] = {}
    matches: list[Match] = []
    closed: set[str] = set()
    for dish in session.scalars(stmt).unique():
        restaurant = dish.restaurant
        view = views.get(restaurant.id)
        if view is None:
            view = views[restaurant.id] = restaurant_view(restaurant, ctx)
            named = (
                restaurant_names_match
                and bool(tokens)
                and text_matches(tokens, f"{restaurant.name} {restaurant.cuisine}")
            )
            criteria_for[restaurant.id] = without_words if named else ctx.criteria
        eta = _dish_eta(dish, view)
        searchable = f"{dish.name} {restaurant.cuisine}"
        criteria = criteria_for[restaurant.id]
        if dish_rejection_reasons(dish, criteria, eta_minutes=eta, searchable_text=searchable):
            continue
        if not include_closed and not view.availability.accepting_orders:
            closed.add(restaurant.id)
            continue
        matches.append(Match(dish, view, eta))
    return matches, len(closed)


def _closed_note(ctx: SearchContext, closed_count: int) -> None:
    if closed_count:
        ctx.notes.append(
            f"{closed_count} more restaurant(s) match but are not accepting orders right now; "
            "add include_closed=true to see them."
        )


# ---------------------------------------------------------------------------
# Public service functions
# ---------------------------------------------------------------------------


def search_restaurants(
    session: Session,
    user: User | None,
    params: RestaurantSearchParams,
    settings: Settings,
    now: datetime,
) -> RestaurantPage:
    ctx = resolve_context(session, user, params, settings, now, city_param=params.city)
    _require_location(ctx, params.max_eta_minutes is not None or params.sort in ("eta", "distance"))
    matches, closed_count = _find_matches(
        session,
        ctx,
        cuisine=params.cuisine,
        min_restaurant_rating=params.min_restaurant_rating,
        include_closed=params.include_closed,
        restaurant_names_match=True,
    )
    _closed_note(ctx, closed_count)

    dish_sort = {"price": "price", "eta": "eta"}.get(params.sort, "recommended")
    groups: dict[str, list[Match]] = {}
    for match in matches:
        groups.setdefault(match.view.restaurant.id, []).append(match)
    for group in groups.values():
        group.sort(key=lambda m: _dish_sort_key(dish_sort, m.dish, m.eta, m.view))

    def restaurant_key(group: list[Match]) -> tuple:
        view = group[0].view
        r = view.restaurant
        etas = [m.eta for m in group if m.eta is not None]
        fastest = min(etas) if etas else _INF
        distance = view.delivery.distance_km
        if params.sort == "rating":
            return (-r.rating, r.id)
        if params.sort == "eta":
            return (fastest, r.id)
        if params.sort == "price":
            return (min(m.dish.price_paise for m in group), r.id)
        if params.sort == "distance":
            return (distance if distance is not None else _INF, r.id)
        if params.sort == "name":
            return (r.name.lower(), r.id)
        return (not view.availability.accepting_orders, -r.rating, fastest, r.id)

    ordered = sorted(groups.values(), key=restaurant_key)
    page = ordered[params.offset : params.offset + params.limit]
    counts = _dish_counts(session, [g[0].view.restaurant.id for g in page])
    items = []
    for group in page:
        view = group[0].view
        etas = [m.eta for m in group if m.eta is not None]
        items.append(
            RestaurantResult(
                **_restaurant_fields(view, counts.get(view.restaurant.id, 0)),
                matching_dish_count=len(group),
                fastest_eta_minutes=min(etas) if etas else None,
                cheapest_matching_price=paise_to_rupees(min(m.dish.price_paise for m in group)),
                matching_dishes=[
                    dish_out(m.dish, m.view) for m in group[: params.dishes_per_restaurant]
                ],
            )
        )
    return RestaurantPage(
        items=items,
        total=len(ordered),
        limit=params.limit,
        offset=params.offset,
        next_offset=_page_bounds(len(ordered), params.offset, params.limit),
        applied_filters=ctx.applied(),
    )


def search_dishes(
    session: Session,
    user: User | None,
    params: DishSearchParams,
    settings: Settings,
    now: datetime,
) -> DishPage:
    ctx = resolve_context(session, user, params, settings, now, city_param=params.city)
    _require_location(ctx, params.max_eta_minutes is not None or params.sort == "eta")
    matches, closed_count = _find_matches(
        session,
        ctx,
        cuisine=params.cuisine,
        min_restaurant_rating=params.min_restaurant_rating,
        include_closed=params.include_closed,
        restaurant_names_match=False,
    )
    _closed_note(ctx, closed_count)
    matches.sort(key=lambda m: _dish_sort_key(params.sort, m.dish, m.eta, m.view))
    page = matches[params.offset : params.offset + params.limit]
    briefs: dict[str, RestaurantBrief] = {}
    items = []
    for m in page:
        brief = briefs.get(m.view.restaurant.id) or _brief(m.view)
        briefs[m.view.restaurant.id] = brief
        items.append(DishResult(**dish_out(m.dish, m.view).model_dump(), restaurant=brief))
    return DishPage(
        items=items,
        total=len(matches),
        limit=params.limit,
        offset=params.offset,
        next_offset=_page_bounds(len(matches), params.offset, params.limit),
        applied_filters=ctx.applied(),
    )


def normalize_id(value: str) -> str:
    """Official ids are upper-case ("R001", "D0001"); accept "r001" too."""
    return value.strip().upper()


def _get_restaurant(session: Session, restaurant_id: str) -> Restaurant:
    restaurant = session.get(Restaurant, normalize_id(restaurant_id))
    if restaurant is None:
        raise RestaurantNotFoundError()
    return restaurant


def _menu_dishes(session: Session, restaurant_id: str) -> list[Dish]:
    return list(
        session.scalars(
            select(Dish)
            .where(Dish.restaurant_id == restaurant_id)
            .options(selectinload(Dish.allergen_rows))
            .order_by(Dish.id)
        )
    )


def get_restaurant(
    session: Session,
    user: User | None,
    restaurant_id: str,
    location: LocationParams,
    settings: Settings,
    now: datetime,
) -> RestaurantDetail:
    restaurant = _get_restaurant(session, restaurant_id)
    params = DishFilterParams(lat=location.lat, lng=location.lng)
    ctx = resolve_context(
        session, user, params, settings, now, scope_to_city=False, restaurant_city=restaurant.city
    )
    view = restaurant_view(restaurant, ctx)
    dishes = _menu_dishes(session, restaurant.id)
    suitable = sum(
        1
        for d in dishes
        if not dish_rejection_reasons(d, ctx.criteria, eta_minutes=_dish_eta(d, view))
    )
    return RestaurantDetail(
        **_restaurant_fields(view, len(dishes)),
        suitable_dish_count=suitable,
        applied_filters=ctx.applied(),
    )


def get_menu(
    session: Session,
    user: User | None,
    restaurant_id: str,
    params: MenuParams,
    settings: Settings,
    now: datetime,
) -> MenuPage:
    restaurant = _get_restaurant(session, restaurant_id)
    ctx = resolve_context(
        session, user, params, settings, now, scope_to_city=False, restaurant_city=restaurant.city
    )
    view = restaurant_view(restaurant, ctx)
    _require_location(ctx, params.max_eta_minutes is not None or params.sort == "eta")
    if view.delivery.in_your_city is False:
        ctx.notes.append(
            f"This restaurant is in {restaurant.city}, not in your delivery city, "
            "so it cannot deliver to you and has no ETA."
        )
    if not view.availability.accepting_orders:
        ctx.notes.append(f"{restaurant.name} is not accepting orders right now.")

    dishes = _menu_dishes(session, restaurant.id)
    rows: list[tuple[Dish, int | None, list[str]]] = []
    hidden = 0
    for dish in dishes:
        eta = _dish_eta(dish, view)
        reasons = dish_rejection_reasons(dish, ctx.criteria, eta_minutes=eta)
        if reasons and not params.include_unsuitable:
            hidden += 1
            continue
        rows.append((dish, eta, reasons))
    if hidden:
        ctx.notes.append(
            f"{hidden} dish(es) were left out because they do not match your profile or "
            "filters; add include_unsuitable=true to see them with the reasons."
        )
    rows.sort(key=lambda row: _dish_sort_key(params.sort, row[0], row[1], view))
    page = rows[params.offset : params.offset + params.limit]
    items = [
        dish_out(dish, view, reasons if params.include_unsuitable else None)
        for dish, _, reasons in page
    ]
    return MenuPage(
        restaurant=RestaurantOut(**_restaurant_fields(view, len(dishes))),
        items=items,
        hidden_dish_count=hidden,
        total=len(rows),
        limit=params.limit,
        offset=params.offset,
        next_offset=_page_bounds(len(rows), params.offset, params.limit),
        applied_filters=ctx.applied(),
    )


def get_dish(
    session: Session,
    user: User | None,
    dish_id: str,
    location: LocationParams,
    settings: Settings,
    now: datetime,
) -> DishDetail:
    dish = session.scalars(
        select(Dish)
        .where(Dish.id == normalize_id(dish_id))
        .options(selectinload(Dish.allergen_rows), selectinload(Dish.restaurant))
    ).one_or_none()
    if dish is None:
        raise DishNotFoundError()
    params = DishFilterParams(lat=location.lat, lng=location.lng)
    ctx = resolve_context(
        session,
        user,
        params,
        settings,
        now,
        scope_to_city=False,
        restaurant_city=dish.restaurant.city,
    )
    view = restaurant_view(dish.restaurant, ctx)
    reasons = dish_rejection_reasons(dish, ctx.criteria, eta_minutes=_dish_eta(dish, view))
    return DishDetail(
        **dish_out(dish, view, reasons).model_dump(),
        restaurant=_brief(view),
        applied_filters=ctx.applied(),
    )


def list_cities(session: Session) -> CityList:
    rows = session.execute(select(Restaurant.city, func.count()).group_by(Restaurant.city)).all()
    counts = {row[0]: row[1] for row in rows}
    items = []
    for city in City:
        reference = _reference_point(session, city) if counts.get(city) else None
        items.append(
            CityOut(
                name=city,
                aliases=sorted(
                    alias
                    for alias, target in CITY_ALIASES.items()
                    if target is city and alias != city.value.lower()
                ),
                restaurant_count=counts.get(city, 0),
                reference_point=(
                    ReferencePoint(lat=reference.lat, lng=reference.lng) if reference else None
                ),
            )
        )
    return CityList(items=items)


def list_cuisines(session: Session, city: City | None) -> CuisineList:
    stmt = select(Restaurant.cuisine, func.count()).group_by(Restaurant.cuisine)
    if city is not None:
        stmt = stmt.where(Restaurant.city == city)
    rows = session.execute(stmt.order_by(Restaurant.cuisine)).all()
    return CuisineList(items=[CuisineOut(name=row[0], restaurant_count=row[1]) for row in rows])

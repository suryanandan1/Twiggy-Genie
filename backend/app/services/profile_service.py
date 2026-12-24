"""Profile rules: diet, allergens, city, default budget and delivery address.

The route handlers only parse the request and call these functions. Every
function receives the *authenticated* ``User`` object (from the token), never
a user id from the request, so one user cannot read or change another's
profile.

Rules (each one is tested):

- diet: veg, jain, eggetarian or nonveg (synonyms are normalised in the
  request schema; vegan is refused because the data cannot check it).
- allergens: the whole list is replaced. Words the menu data can check are
  stored as canonical allergen rows; real allergies it cannot check (fish,
  sesame...) go to ``untracked_allergens`` and are never dropped (P12).
  Unknown words were already refused by the schema (no guessing).
- city: must be one of the dataset's cities AND have restaurants in the
  database right now.
- default budget: rupees in the API, integer paise in the database.
- delivery address: exactly one default address per user. Coordinates must
  be within CITY_RADIUS_KM of the city's reference point; without them the
  reference point itself is used (policy P05) and marked ``city_reference``.
  Changing the city while a hand-entered address points elsewhere is refused,
  so an order can never go to an address in a different city by accident.
"""

import logging
from statistics import fmean

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.db.session import begin_change
from app.domain.dietary import normalize_allergens
from app.domain.geography import CITY_RADIUS_KM, City, haversine_km
from app.domain.money import decimal_rupees_to_paise, paise_to_rupees
from app.models import DeliveryAddress, Restaurant, User, UserAllergen, UserProfile
from app.models.enums import AddressLocationSource, RestaurantLocationSource
from app.schemas.profile import AddressIn, AddressOut, ProfileOut, ProfileUpdate
from app.utils.time import utc_now

logger = logging.getLogger(__name__)

REFERENCE_ADDRESS_LABEL = "City reference point"


class CatalogUnavailableError(AppError):
    """The restaurant catalogue has not been seeded, so cities cannot be checked."""

    status_code = 503
    code = "catalog_unavailable"

    def __init__(self) -> None:
        super().__init__("The restaurant catalogue is not loaded yet. Please try again later.")


class ProfileRuleError(AppError):
    """A well-formed request that breaks a profile rule (422)."""

    status_code = 422


def _rule_error(code: str, message: str, field: str) -> ProfileRuleError:
    return ProfileRuleError(
        message, code=code, details=[{"field": field, "message": message, "type": code}]
    )


# ---------------------------------------------------------------------------
# City checks and reference points (policy P05)
# ---------------------------------------------------------------------------


def ensure_city_is_served(session: Session, city: City) -> None:
    """Raise unless ``city`` has at least one restaurant in the database."""
    in_city = session.scalar(select(func.count()).where(Restaurant.city == city)) or 0
    if in_city:
        return
    if not session.scalar(select(func.count()).select_from(Restaurant)):
        raise CatalogUnavailableError()
    raise _rule_error("city_not_served", f"No restaurants are available in {city} yet.", "city")


def city_reference_point(session: Session, city: City) -> tuple[float, float]:
    """The mean of the city's real restaurant coordinates, rounded to 5 decimals.

    Same formula as the dataset pipeline (app.dataset.validate:
    city_reference_points), so the point is derived from data, never typed in.
    Restaurants whose own location was simulated are left out.
    """
    rows = session.execute(
        select(Restaurant.lat, Restaurant.lng).where(
            Restaurant.city == city,
            Restaurant.location_source == RestaurantLocationSource.DATASET,
        )
    ).all()
    if not rows:
        ensure_city_is_served(session, city)  # raises the right error
        raise _rule_error(
            "city_not_served", f"No restaurant locations are known in {city}.", "city"
        )
    return round(fmean(r.lat for r in rows), 5), round(fmean(r.lng for r in rows), 5)


# ---------------------------------------------------------------------------
# Reading
# ---------------------------------------------------------------------------


def default_address(user: User) -> DeliveryAddress | None:
    return next((a for a in user.addresses if a.is_default), None)


def profile_out(user: User) -> ProfileOut:
    profile = user.profile
    if profile is None:  # every account gets a profile; this is defensive
        raise AppError("Profile not found.", code="not_found", status_code=404)
    address = default_address(user)
    budget = profile.default_budget_paise
    return ProfileOut(
        name=profile.display_name,
        diet=profile.diet,
        allergens=sorted(a.value for a in profile.allergens),
        untracked_allergens=sorted(profile.untracked_allergens),
        city=profile.city,
        default_budget=paise_to_rupees(budget) if budget is not None else None,
        default_budget_paise=budget,
        delivery_address=(
            AddressOut(
                label=address.label,
                line1=address.line1,
                line2=address.line2,
                pincode=address.pincode,
                city=address.city,
                lat=address.lat,
                lng=address.lng,
                location_source=address.location_source,
            )
            if address is not None
            else None
        ),
        updated_at=max(profile.updated_at, address.updated_at if address else profile.updated_at),
    )


# ---------------------------------------------------------------------------
# Changing
# ---------------------------------------------------------------------------


def _set_allergens(profile: UserProfile, words: list[str]) -> None:
    normalized = normalize_allergens(words)
    # The schema already refused unknown words; this is a second line of defence.
    if normalized.unrecognized:
        raise _rule_error("unknown_allergen", "Unrecognised allergen.", "allergens")
    wanted = normalized.canonical
    # Change only what differs, so unchanged rows are not deleted and re-added.
    for row in list(profile.allergen_rows):
        if row.allergen not in wanted:
            profile.allergen_rows.remove(row)
    for allergen in sorted(wanted - profile.allergens):
        profile.allergen_rows.append(UserAllergen(allergen=allergen))
    profile.untracked_allergens = sorted(normalized.unsupported)


def _write_address(session: Session, user: User, city: City, given: AddressIn | None) -> None:
    """Make ``given`` (or the city reference point) the user's default address."""
    reference = city_reference_point(session, city)
    if given is not None and given.lat is not None and given.lng is not None:
        distance = haversine_km(given.lat, given.lng, *reference)
        if distance > CITY_RADIUS_KM:
            raise _rule_error(
                "address_outside_city",
                f"These coordinates are more than {CITY_RADIUS_KM:g} km from {city}.",
                "address",
            )
        lat, lng, source = given.lat, given.lng, AddressLocationSource.USER_PROVIDED
    else:
        lat, lng = reference
        source = AddressLocationSource.CITY_REFERENCE

    address = default_address(user)
    if address is None:
        address = DeliveryAddress(is_default=True)
        user.addresses.append(address)
    if given is None:
        address.label = REFERENCE_ADDRESS_LABEL
        address.line1 = f"{city} (no street address given)"
        address.line2 = None
        address.pincode = None
    else:
        address.label = given.label
        address.line1 = given.line1
        address.line2 = given.line2
        address.pincode = given.pincode
    address.city = city
    address.lat = lat
    address.lng = lng
    address.location_source = source


def apply_profile_changes(session: Session, user: User, changes: ProfileUpdate) -> None:
    """Apply only the fields present in ``changes``. Does not commit."""
    profile = user.profile
    if profile is None:
        profile = user.profile = UserProfile()
    sent = changes.model_fields_set

    if "name" in sent:
        profile.display_name = changes.name
    if "diet" in sent:
        profile.diet = changes.diet
    if "allergens" in sent and changes.allergens is not None:
        _set_allergens(profile, changes.allergens)
    if "default_budget" in sent:
        profile.default_budget_paise = (
            decimal_rupees_to_paise(changes.default_budget)
            if changes.default_budget is not None
            else None
        )

    new_city = changes.city if "city" in sent else profile.city
    if "city" in sent and changes.city is not None:
        ensure_city_is_served(session, changes.city)

    current = default_address(user)
    if "address" in sent:
        if new_city is None:
            raise _rule_error("address_needs_city", "Set a city before an address.", "address")
        _write_address(session, user, new_city, changes.address)
    elif new_city is not None and (current is None or current.city != new_city):
        if current is not None and current.location_source is AddressLocationSource.USER_PROVIDED:
            raise _rule_error(
                "address_city_mismatch",
                f"Your saved address is in {current.city}. Send a new address for {new_city}, "
                'or send "address": null to use the city\'s reference point.',
                "address",
            )
        _write_address(session, user, new_city, None)
    profile.city = new_city
    # Set explicitly: changing only allergen rows does not update this row.
    profile.updated_at = utc_now()


def update_profile(session: Session, user: User, changes: ProfileUpdate) -> ProfileOut:
    """PATCH /api/profile: apply the changes in one transaction."""
    try:
        begin_change(session)
        apply_profile_changes(session, user, changes)
        session.commit()
    except Exception:
        session.rollback()
        raise
    logger.info(
        "profile updated",
        extra={"user_id": str(user.id), "fields": sorted(changes.model_fields_set)},
    )
    return profile_out(user)

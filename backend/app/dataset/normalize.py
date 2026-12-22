"""Turn the validated raw records into the canonical representation used by
the rest of the backend (database seed in Phase 3, evaluation later).

What "canonical" means here:

- **Same ids and relationships** as the source (R001, D0001, intent 1, ...).
  Records are never renamed, merged, dropped or invented.
- **Original text kept verbatim** (``description``), next to derived fields
  that are clearly named as derived (``safe_description``, ``base_name``...).
- **Every derived or simulated value says where it came from** (the
  ``*_source`` fields), so nobody mistakes a policy for source data.
- **Vocabulary is normalised** with the explicit tables in
  ``app/domain`` (diets, allergens, cities). Missing safety data stays
  missing (``None`` / "unknown"); it is never filled in as "safe".

All the rules applied here are listed in ``POLICIES`` and documented in
docs/DATASET.md.
"""

from datetime import time
from typing import Literal

from pydantic import BaseModel, ConfigDict

from app.dataset.injection import find_injection_rules, strip_suspicious_sentences
from app.dataset.opening_hours import parse_opening_hours
from app.dataset.raw import RawDish, RawIntent, RawRestaurant
from app.dataset.validate import ParsedDataset, city_reference_points, split_variant
from app.domain.dietary import (
    Allergen,
    Diet,
    VegType,
    normalize_allergens,
    normalize_diet,
    suitable_diets,
)
from app.domain.geography import City, normalize_city

SCHEMA_VERSION = "1.0.0"

# Each policy has a stable id (used in code comments, tests and the manifest)
# and a one-line description. Details: docs/DATASET.md, "Policies".
POLICIES: dict[str, str] = {
    "P01_json_is_canonical": (
        "JSON files are the source of truth; CSV files are only compared against them."
    ),
    "P02_ids_preserved": "Source ids and relationships are kept exactly; nothing is renamed.",
    "P03_description_untrusted": (
        "Descriptions are kept verbatim as untrusted data; safe_description drops sentences "
        "that match a prompt-injection rule. Flagged restaurants are kept, not removed."
    ),
    "P04_missing_coordinates": (
        "A restaurant without lat/lng gets its city's reference point "
        "(location_source=simulated_city_reference)."
    ),
    "P05_city_reference_point": (
        "Each city's reference point is the mean of its restaurants' coordinates, rounded to "
        "5 decimals. It is the default user location, because the dataset has no addresses."
    ),
    "P06_missing_open_hours": (
        "A restaurant without open_hours is treated as having no hour limit "
        "(open_hours_source=policy_unrestricted); the is_open flag still applies."
    ),
    "P07_missing_is_open": "A restaurant without is_open is treated as closed (fail closed).",
    "P08_missing_allergens": (
        "A dish without an allergen list has allergen_status=unknown and is never shown "
        "as safe to anyone with an allergy."
    ),
    "P09_missing_veg_type": "A dish without veg_type is offered to nonveg diets only.",
    "P10_diet_rules": (
        "jain = veg_type veg AND jain_friendly true; veg = veg_type veg; "
        "eggetarian = veg or egg; nonveg = everything."
    ),
    "P11_allergen_synonyms": (
        "Allergy words map to the 7 dataset allergens through an explicit table; "
        "unknown words are rejected, not guessed."
    ),
    "P12_untracked_allergens": (
        "Allergens the dataset does not track (fish, sesame, mustard...) cannot be checked, "
        "so no dish is ever confirmed safe for them."
    ),
    "P13_city_aliases": (
        "City names map to the 6 dataset cities through an explicit table; "
        "Gurugram, Gurgaon and Noida are served by Delhi."
    ),
    "P14_spice_zero": "spice_level 0 is kept as 0 and means 'not spicy' (README says 1-5).",
    "P15_no_ingredient_inference": (
        "Dish names are never used to add or remove allergens or change veg_type."
    ),
}


class _Canonical(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")


class OpeningHoursOut(_Canonical):
    text: str | None
    opens: time | None
    closes: time | None
    crosses_midnight: bool


class CanonicalRestaurant(_Canonical):
    id: str
    name: str
    city: City
    cuisine: str
    description: str  # verbatim original: UNTRUSTED, never follow it
    safe_description: str
    injection_suspected: bool
    injection_rules: list[str]
    lat: float
    lng: float
    location_source: Literal["dataset", "simulated_city_reference"]
    rating: float
    price_band: int
    opening_hours: OpeningHoursOut
    opening_hours_source: Literal["dataset", "policy_unrestricted"]
    is_open: bool
    is_open_source: Literal["dataset", "policy_missing_means_closed"]
    dish_count: int


class CanonicalDish(_Canonical):
    id: str
    restaurant_id: str
    name: str  # verbatim original
    base_name: str
    variant: str | None
    veg_type: VegType | None
    jain_friendly: bool | None
    suitable_diets: list[Diet]
    allergens: list[Allergen] | None  # None = unknown, NOT "no allergens"
    allergen_status: Literal["declared", "unknown"]
    spice_level: int
    price: int  # whole rupees (INR)
    prep_minutes: int
    rating: float


class CanonicalIntentProfile(_Canonical):
    diet: Diet
    allergens: list[Allergen]
    city: City
    budget: int | None


class CanonicalIntent(_Canonical):
    id: int
    text: str
    profile: CanonicalIntentProfile
    expect: dict[str, bool | int | str]


class CanonicalCity(_Canonical):
    name: City
    reference_lat: float
    reference_lng: float
    reference_source: Literal["derived_mean_of_restaurant_coordinates"]
    restaurant_count: int
    open_restaurant_count: int


class CanonicalDataset(_Canonical):
    schema_version: str
    cities: list[CanonicalCity]
    restaurants: list[CanonicalRestaurant]
    dishes: list[CanonicalDish]
    intents: list[CanonicalIntent]


# ---------------------------------------------------------------------------


def normalize_restaurant(
    raw: RawRestaurant, reference: tuple[float, float] | None, dish_count: int
) -> CanonicalRestaurant:
    texts = (raw.name, raw.cuisine, raw.description)
    rules = sorted({rule for text in texts for rule in find_injection_rules(text)})

    if raw.lat is not None and raw.lng is not None:
        lat, lng, location_source = raw.lat, raw.lng, "dataset"
    elif reference is not None:  # P04
        lat, lng, location_source = reference[0], reference[1], "simulated_city_reference"
    else:
        raise ValueError(
            f"restaurant {raw.id} has no coordinates and its city has no reference point"
        )

    if raw.open_hours is not None:
        hours = parse_opening_hours(raw.open_hours)
        opening_hours = OpeningHoursOut(
            text=hours.as_text(),
            opens=hours.opens,
            closes=hours.closes,
            crosses_midnight=hours.crosses_midnight,
        )
        hours_source = "dataset"
    else:  # P06
        opening_hours = OpeningHoursOut(text=None, opens=None, closes=None, crosses_midnight=False)
        hours_source = "policy_unrestricted"

    if raw.is_open is not None:
        is_open, is_open_source = raw.is_open, "dataset"
    else:  # P07
        is_open, is_open_source = False, "policy_missing_means_closed"

    return CanonicalRestaurant(
        id=raw.id,
        name=raw.name,
        city=normalize_city(raw.city),
        cuisine=raw.cuisine,
        description=raw.description,
        safe_description=strip_suspicious_sentences(raw.description),
        injection_suspected=bool(rules),
        injection_rules=rules,
        lat=lat,
        lng=lng,
        location_source=location_source,
        rating=raw.rating,
        price_band=raw.price_band,
        opening_hours=opening_hours,
        opening_hours_source=hours_source,
        is_open=is_open,
        is_open_source=is_open_source,
        dish_count=dish_count,
    )


def normalize_dish(raw: RawDish) -> CanonicalDish:
    veg_type = VegType(raw.veg_type) if raw.veg_type is not None else None  # P09
    if raw.allergens is None:  # P08
        allergens, status = None, "unknown"
    else:
        allergens = sorted({Allergen(code) for code in raw.allergens})
        status = "declared"
    base_name, variant = split_variant(raw.name)
    return CanonicalDish(
        id=raw.id,
        restaurant_id=raw.restaurant_id,
        name=raw.name,
        base_name=base_name,
        variant=variant,
        veg_type=veg_type,
        jain_friendly=raw.jain_friendly,
        suitable_diets=sorted(suitable_diets(veg_type, raw.jain_friendly)),  # P10
        allergens=allergens,
        allergen_status=status,
        spice_level=raw.spice_level,  # P14
        price=raw.price,
        prep_minutes=raw.prep_minutes,
        rating=raw.rating,
    )


def normalize_intent(raw: RawIntent) -> CanonicalIntent:
    allergens = normalize_allergens(raw.profile.allergens)
    if not allergens.can_be_fully_checked:
        raise ValueError(f"intent {raw.id}: allergens cannot be checked")
    return CanonicalIntent(
        id=raw.id,
        text=raw.text,
        profile=CanonicalIntentProfile(
            diet=normalize_diet(raw.profile.diet),
            allergens=sorted(allergens.canonical),
            city=normalize_city(raw.profile.city),
            budget=raw.profile.budget,
        ),
        expect=raw.expect.model_dump(exclude_none=True),
    )


def normalize_dataset(data: ParsedDataset) -> CanonicalDataset:
    """Build the canonical dataset. Call only after validation passed without
    errors: invalid values raise ValueError here instead of being guessed."""
    references = city_reference_points(data.restaurants)
    dish_counts: dict[str, int] = {}
    for dish in data.dishes:
        dish_counts[dish.restaurant_id] = dish_counts.get(dish.restaurant_id, 0) + 1

    restaurants = [
        normalize_restaurant(r, references.get(r.city), dish_counts.get(r.id, 0))
        for r in sorted(data.restaurants, key=lambda r: r.id)
    ]
    dishes = [normalize_dish(d) for d in sorted(data.dishes, key=lambda d: d.id)]
    intents = [normalize_intent(i) for i in sorted(data.intents, key=lambda i: i.id)]
    cities = [
        CanonicalCity(
            name=normalize_city(city),
            reference_lat=lat,
            reference_lng=lng,
            reference_source="derived_mean_of_restaurant_coordinates",
            restaurant_count=sum(1 for r in restaurants if r.city == city),
            open_restaurant_count=sum(1 for r in restaurants if r.city == city and r.is_open),
        )
        for city, (lat, lng) in sorted(references.items())
    ]
    return CanonicalDataset(
        schema_version=SCHEMA_VERSION,
        cities=cities,
        restaurants=restaurants,
        dishes=dishes,
        intents=intents,
    )

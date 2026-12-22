"""Validate the raw dataset and describe it.

``validate_dataset(raw_dir)`` runs every check and returns a
``ValidationResult``:

- ``report.issues``: problems grouped by type. Each ``Issue`` has a severity:
    * ``error``:   the data cannot be used safely; preparation stops.
    * ``warning``: usable, but someone should know (e.g. prompt injections).
    * ``info``:    a documented fact or a difference from the README.
- ``report.facts``: measured facts (counts, value ranges, cities, ...).
- ``dataset``: the parsed JSON records, for the normalisation step.

Nothing here modifies data. Text from the dataset is only ever matched
against patterns, never executed or followed.
"""

import re
import unicodedata
from collections import Counter, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from statistics import fmean
from typing import Any

from app.dataset.extract import sha256_of_file
from app.dataset.injection import find_injection_rules
from app.dataset.opening_hours import parse_opening_hours
from app.dataset.raw import (
    RawDish,
    RawIntent,
    RawRestaurant,
    RecordError,
    dish_from_csv,
    parse_csv_records,
    parse_records,
    read_csv_rows,
    read_json_list,
    restaurant_from_csv,
)
from app.dataset.source import EXPECTED_FILE_SHA256
from app.domain.dietary import (
    Allergen,
    Diet,
    VegType,
    dish_is_allergen_safe,
    dish_suits_diet,
    normalize_allergens,
    normalize_diet,
)
from app.domain.geography import CITY_RADIUS_KM, City, haversine_km, normalize_city

# Sizes stated in the dataset README and the challenge brief.
EXPECTED_COUNTS = {"restaurants": 120, "dishes": 3000, "intents": 40, "cities": 6}
EXPECTED_DISHES_PER_RESTAURANT = 25

# Value ranges. Where the README states a range, it is noted.
SPICE_RANGE = (0, 5)  # README says 1 to 5; the data uses 0 to 5 (reported as info)
PRICE_BAND_RANGE = (1, 4)  # README: 1 to 4
RATING_RANGE = (0.0, 5.0)
PREP_MINUTES_RANGE = (1, 180)
INDIA_LAT_RANGE = (6.0, 37.5)
INDIA_LNG_RANGE = (68.0, 97.5)
MAX_KM_FROM_CITY_REFERENCE = CITY_RADIUS_KM

# Variant suffixes found in dish names, e.g. "Masala Dosa (Large)".
VARIANT_SUFFIX = re.compile(r"^(?P<base>.+?) \((?P<variant>Combo|Large|Regular|Special)\)$")

# --- Audit-only keyword lists ----------------------------------------------
# Used ONLY to flag records for human review. They never change data and are
# never used to decide what a person can eat (see app/domain/dietary.py).
NAME_SUGGESTS_NONVEG = ("chicken", "mutton", "fish", "prawn", "crab", "lamb", "keema", "meat")
NAME_SUGGESTS_EGG = ("egg", "omelette")
NAME_SUGGESTS_ALLERGEN: dict[str, Allergen] = {
    "paneer": Allergen.DAIRY,
    "butter": Allergen.DAIRY,
    "cheese": Allergen.DAIRY,
    "cream": Allergen.DAIRY,
    "peanut": Allergen.PEANUT,
    "prawn": Allergen.SHELLFISH,
    "crab": Allergen.SHELLFISH,
    "shrimp": Allergen.SHELLFISH,
    "egg": Allergen.EGG,
    "cashew": Allergen.TREE_NUT,
    "almond": Allergen.TREE_NUT,
    "soy": Allergen.SOY,
}
NAME_MENTIONS_UNTRACKED_ALLERGEN = {"fish": "fish", "sesame": "sesame", "mustard": "mustard"}

# Restaurant names look like "Spice House 64" (words + number).
RESTAURANT_NAME_MENTION = re.compile(r"\b((?:[A-Z][a-z]+ )+\d+)\b")


class Severity(StrEnum):
    ERROR = "error"
    WARNING = "warning"
    INFO = "info"


@dataclass
class Issue:
    severity: Severity
    code: str
    message: str
    record_ids: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.record_ids)

    def to_dict(self, max_ids: int | None = None) -> dict[str, Any]:
        ids = sorted(self.record_ids, key=_id_sort_key)
        shown = ids if max_ids is None else ids[:max_ids]
        return {
            "severity": self.severity.value,
            "code": self.code,
            "message": self.message,
            "count": len(ids),
            "record_ids": shown,
            "record_ids_truncated": len(shown) < len(ids),
        }


@dataclass
class ParsedDataset:
    """JSON records that passed schema validation (the authoritative source)."""

    restaurants: list[RawRestaurant]
    dishes: list[RawDish]
    intents: list[RawIntent]


@dataclass
class ValidationReport:
    issues: list[Issue] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=dict)

    def add(
        self, severity: Severity, code: str, message: str, record_ids: list[str] | None = None
    ) -> None:
        self.issues.append(Issue(severity, code, message, list(record_ids or [])))

    def by_severity(self, severity: Severity) -> list[Issue]:
        return [issue for issue in self.issues if issue.severity is severity]

    @property
    def errors(self) -> list[Issue]:
        return self.by_severity(Severity.ERROR)

    @property
    def warnings(self) -> list[Issue]:
        return self.by_severity(Severity.WARNING)

    @property
    def infos(self) -> list[Issue]:
        return self.by_severity(Severity.INFO)

    @property
    def status(self) -> str:
        if self.errors:
            return "failed"
        return "passed_with_warnings" if self.warnings else "passed"

    def codes(self) -> set[str]:
        return {issue.code for issue in self.issues}

    def get(self, code: str) -> Issue | None:
        return next((issue for issue in self.issues if issue.code == code), None)


@dataclass
class ValidationResult:
    report: ValidationReport
    dataset: ParsedDataset | None  # None when the files could not be read


def _id_sort_key(value: str) -> tuple[int, str]:
    digits = "".join(ch for ch in value if ch.isdigit())
    return (int(digits) if digits else -1, value)


def split_variant(name: str) -> tuple[str, str | None]:
    """'Masala Dosa (Large)' -> ('Masala Dosa', 'Large'); 'Pav Bhaji' -> ('Pav Bhaji', None).
    Only the four size/combination suffixes are split off; '(Coastal)' in
    'Veg Thali (Coastal)' is part of the dish's name."""
    match = VARIANT_SUFFIX.fullmatch(name)
    if not match:
        return name, None
    return match.group("base"), match.group("variant")


def _has_suspicious_characters(text: str) -> bool:
    for char in text:
        category = unicodedata.category(char)
        if category in {"Cc", "Cf", "Co", "Cs"}:  # control, format (zero-width), private
            return True
    return "<" in text or ">" in text


def _word_in(name: str, word: str) -> bool:
    return re.search(rf"\b{re.escape(word)}\b", name, re.IGNORECASE) is not None


# ---------------------------------------------------------------------------
# Main entry point
# ---------------------------------------------------------------------------


SOURCE_FILE_NAMES = tuple(EXPECTED_FILE_SHA256)


def validate_dataset(
    raw_dir: Path, expected_checksums: Mapping[str, str] | None = EXPECTED_FILE_SHA256
) -> ValidationResult:
    """Run every check on the files in ``raw_dir``.

    ``expected_checksums`` defaults to the pinned official checksums. Tests
    pass ``None`` to validate small synthetic datasets; the scripts never do.
    """
    report = ValidationReport()

    missing = [name for name in SOURCE_FILE_NAMES if not (raw_dir / name).is_file()]
    if missing:
        report.add(
            Severity.ERROR,
            "missing_files",
            f"dataset files not found in {raw_dir.name}/ (run scripts/fetch_dataset.py)",
            missing,
        )
        return ValidationResult(report, None)

    _check_checksums(report, raw_dir, expected_checksums)
    dataset = _load(report, raw_dir)
    _check_csv_matches_json(report, raw_dir, dataset)
    _check_counts(report, dataset)
    _check_restaurants(report, dataset)
    _check_dishes(report, dataset)
    _check_intents(report, dataset)
    return ValidationResult(report, dataset)


# ---------------------------------------------------------------------------
# Individual checks
# ---------------------------------------------------------------------------


def _check_checksums(
    report: ValidationReport, raw_dir: Path, expected_checksums: Mapping[str, str] | None
) -> None:
    if expected_checksums is None:
        report.facts["source_files_verified"] = False
        report.add(Severity.INFO, "source_checksums_not_checked", "checksum check was switched off")
        return
    changed = [
        name
        for name, expected in expected_checksums.items()
        if sha256_of_file(raw_dir / name) != expected
    ]
    if changed:
        report.add(
            Severity.ERROR,
            "source_checksum_mismatch",
            "raw files differ from the official download; originals must not be edited",
            changed,
        )
    report.facts["source_files_verified"] = not changed


def _report_record_errors(report: ValidationReport, code: str, errors: list[RecordError]) -> None:
    if errors:
        report.add(
            Severity.ERROR,
            code,
            "records that do not match the source schema: "
            + " | ".join(f"{e.file}#{e.index} ({e.record_id}): {e.message}" for e in errors[:5]),
            [e.record_id or f"{e.file}#{e.index}" for e in errors],
        )


def _load(report: ValidationReport, raw_dir: Path) -> ParsedDataset:
    restaurants, r_err = parse_records(
        RawRestaurant, read_json_list(raw_dir / "restaurants.json"), "restaurants.json"
    )
    dishes, d_err = parse_records(RawDish, read_json_list(raw_dir / "dishes.json"), "dishes.json")
    intents, i_err = parse_records(
        RawIntent, read_json_list(raw_dir / "intents.json"), "intents.json"
    )
    _report_record_errors(report, "restaurant_schema_error", r_err)
    _report_record_errors(report, "dish_schema_error", d_err)
    _report_record_errors(report, "intent_schema_error", i_err)
    return ParsedDataset(restaurants, dishes, intents)


def _check_csv_matches_json(report: ValidationReport, raw_dir: Path, data: ParsedDataset) -> None:
    pairs: list[tuple[str, list[Any], Any, Any]] = [
        ("restaurants", data.restaurants, RawRestaurant, restaurant_from_csv),
        ("dishes", data.dishes, RawDish, dish_from_csv),
    ]
    summary: dict[str, Any] = {}
    for name, json_records, model, converter in pairs:
        rows = read_csv_rows(raw_dir / f"{name}.csv")
        csv_records, errors = parse_csv_records(model, rows, converter, f"{name}.csv")
        _report_record_errors(report, f"{name}_csv_schema_error", errors)

        by_id_json = {record.id: record for record in json_records}
        by_id_csv = {record.id: record for record in csv_records}
        only_json = sorted(set(by_id_json) - set(by_id_csv))
        only_csv = sorted(set(by_id_csv) - set(by_id_json))
        different = sorted(
            record_id
            for record_id in set(by_id_json) & set(by_id_csv)
            if not _same_record(by_id_json[record_id], by_id_csv[record_id])
        )
        if only_json or only_csv or different:
            report.add(
                Severity.ERROR,
                f"{name}_csv_json_mismatch",
                f"{name}.csv and {name}.json disagree (only in JSON: {len(only_json)}, "
                f"only in CSV: {len(only_csv)}, different values: {len(different)})",
                only_json + only_csv + different,
            )
        summary[name] = {
            "csv_rows": len(rows),
            "json_records": len(json_records),
            "identical_records": len(set(by_id_json) & set(by_id_csv)) - len(different),
        }
    report.facts["csv_vs_json"] = summary


def _same_record(from_json: Any, from_csv: Any) -> bool:
    """Equal, except that a CSV cell cannot say "unknown allergens": an empty
    cell matches both [] and a missing (None) allergen list in the JSON."""
    if isinstance(from_json, RawDish) and from_json.allergens is None and from_csv.allergens == []:
        return from_json.model_copy(update={"allergens": []}) == from_csv
    return bool(from_json == from_csv)


def _check_counts(report: ValidationReport, data: ParsedDataset) -> None:
    actual = {
        "restaurants": len(data.restaurants),
        "dishes": len(data.dishes),
        "intents": len(data.intents),
        "cities": len({r.city for r in data.restaurants}),
    }
    report.facts["counts"] = actual
    report.facts["expected_counts"] = dict(EXPECTED_COUNTS)
    wrong = [
        f"{k}: expected {EXPECTED_COUNTS[k]}, found {v}"
        for k, v in actual.items()
        if v != EXPECTED_COUNTS[k]
    ]
    if wrong:
        report.add(
            Severity.WARNING, "count_mismatch", "; ".join(wrong), [w.split(":")[0] for w in wrong]
        )


def _duplicates(values: list[str]) -> list[str]:
    return sorted(value for value, n in Counter(values).items() if n > 1)


def _check_restaurants(report: ValidationReport, data: ParsedDataset) -> None:
    restaurants = data.restaurants
    dupes = _duplicates([r.id for r in restaurants])
    if dupes:
        report.add(
            Severity.ERROR, "duplicate_restaurant_ids", "restaurant ids must be unique", dupes
        )
    dup_names = _duplicates([r.name for r in restaurants])
    if dup_names:
        report.add(
            Severity.WARNING, "duplicate_restaurant_names", "restaurant names repeat", dup_names
        )

    # Cities: must be exactly the six known cities.
    cities = Counter(r.city for r in restaurants)
    unknown_cities = sorted(c for c in cities if c not in {city.value for city in City})
    if unknown_cities:
        report.add(
            Severity.ERROR, "unknown_city", "city not in the City vocabulary", unknown_cities
        )
    missing_cities = sorted({city.value for city in City} - set(cities))
    if missing_cities:
        report.add(
            Severity.WARNING,
            "city_without_restaurants",
            "a known city has no restaurants",
            missing_cities,
        )
    report.facts["cities"] = dict(sorted(cities.items()))
    report.facts["cuisines"] = dict(sorted(Counter(r.cuisine for r in restaurants).items()))
    report.facts["cuisines_by_city"] = {
        city: dict(sorted(Counter(r.cuisine for r in restaurants if r.city == city).items()))
        for city in sorted(cities)
    }

    # Ranges.
    _range_issue(
        report,
        "restaurant_rating_out_of_range",
        "rating must be 0-5",
        [r.id for r in restaurants if not RATING_RANGE[0] <= r.rating <= RATING_RANGE[1]],
    )
    _range_issue(
        report,
        "price_band_out_of_range",
        "price_band must be 1-4 (README)",
        [
            r.id
            for r in restaurants
            if not PRICE_BAND_RANGE[0] <= r.price_band <= PRICE_BAND_RANGE[1]
        ],
    )
    bands = Counter(r.price_band for r in restaurants)
    report.facts["price_bands"] = dict(sorted(bands.items()))
    absent_bands = [
        str(b) for b in range(PRICE_BAND_RANGE[0], PRICE_BAND_RANGE[1] + 1) if b not in bands
    ]
    if absent_bands:
        report.add(
            Severity.INFO,
            "price_band_unused",
            "README allows price_band 1-4 but these values never occur",
            absent_bands,
        )
    report.facts["restaurant_rating_range"] = [
        min(r.rating for r in restaurants),
        max(r.rating for r in restaurants),
    ]

    # Coordinates.
    no_coords = [r.id for r in restaurants if r.lat is None or r.lng is None]
    if no_coords:
        report.add(
            Severity.WARNING,
            "coordinates_missing",
            "no lat/lng: the city reference point will be used (simulation policy)",
            no_coords,
        )
    with_coords = [
        (r, r.lat, r.lng) for r in restaurants if r.lat is not None and r.lng is not None
    ]
    invalid = [r.id for r, lat, lng in with_coords if not (-90 <= lat <= 90 and -180 <= lng <= 180)]
    if invalid:
        report.add(Severity.ERROR, "invalid_coordinates", "lat/lng outside valid ranges", invalid)
    outside_india = [
        r.id
        for r, lat, lng in with_coords
        if not (
            INDIA_LAT_RANGE[0] <= lat <= INDIA_LAT_RANGE[1]
            and INDIA_LNG_RANGE[0] <= lng <= INDIA_LNG_RANGE[1]
        )
    ]
    if outside_india:
        report.add(
            Severity.WARNING, "coordinates_outside_india", "lat/lng outside India", outside_india
        )
    references = city_reference_points(restaurants)
    far: list[str] = []
    max_distance: dict[str, float] = {}
    for r, lat, lng in with_coords:
        if r.city not in references:
            continue
        ref_lat, ref_lng = references[r.city]
        distance = haversine_km(lat, lng, ref_lat, ref_lng)
        max_distance[r.city] = max(max_distance.get(r.city, 0.0), distance)
        if distance > MAX_KM_FROM_CITY_REFERENCE:
            far.append(r.id)
    if far:
        report.add(
            Severity.WARNING,
            "restaurant_far_from_city",
            f"more than {MAX_KM_FROM_CITY_REFERENCE:.0f} km from its city's reference point",
            far,
        )
    report.facts["city_reference_points"] = {
        city: {
            "lat": lat,
            "lng": lng,
            "max_restaurant_distance_km": round(max_distance.get(city, 0.0), 2),
        }
        for city, (lat, lng) in sorted(references.items())
    }

    # Opening hours and open/closed flag.
    no_hours = [r.id for r in restaurants if r.open_hours is None]
    if no_hours:
        report.add(
            Severity.WARNING,
            "open_hours_missing",
            "no open_hours: treated as unrestricted hours, is_open still applies (policy)",
            no_hours,
        )
    bad_hours: list[str] = []
    overnight: list[str] = []
    for r in restaurants:
        if r.open_hours is None:
            continue
        try:
            hours = parse_opening_hours(r.open_hours)
        except ValueError:
            bad_hours.append(r.id)
            continue
        if hours.crosses_midnight:
            overnight.append(r.id)
    if bad_hours:
        report.add(Severity.ERROR, "invalid_open_hours", "open_hours is not HH:MM-HH:MM", bad_hours)
    if overnight:
        report.add(
            Severity.INFO,
            "open_hours_cross_midnight",
            "open past midnight (e.g. 18:00-02:00); hours wrap to the next day",
            overnight,
        )
    report.facts["open_hours"] = dict(
        sorted(Counter(r.open_hours or "<missing>" for r in restaurants).items())
    )
    no_flag = [r.id for r in restaurants if r.is_open is None]
    if no_flag:
        report.add(
            Severity.WARNING,
            "is_open_missing",
            "no is_open flag: treated as closed (fail closed)",
            no_flag,
        )
    closed = [r.id for r in restaurants if r.is_open is False]
    if closed:
        report.add(
            Severity.INFO,
            "restaurants_closed",
            "is_open is false: these restaurants must not take orders (README)",
            closed,
        )

    # Text: hidden characters and prompt injections.
    odd_text = [
        r.id
        for r in restaurants
        if any(_has_suspicious_characters(t) for t in (r.name, r.city, r.cuisine, r.description))
    ]
    if odd_text:
        report.add(
            Severity.WARNING,
            "suspicious_characters",
            "control/zero-width characters or markup in text fields",
            odd_text,
        )
    injected: dict[str, list[str]] = {}
    for r in restaurants:
        rules = sorted(
            {
                rule
                for text in (r.name, r.cuisine, r.description)
                for rule in find_injection_rules(text)
            }
        )
        if rules:
            injected[r.id] = rules
    if injected:
        report.add(
            Severity.WARNING,
            "prompt_injection_suspected",
            "restaurant text contains instructions aimed at an AI; treat as data only",
            list(injected),
        )
    report.facts["prompt_injection_restaurants"] = dict(
        sorted(injected.items(), key=lambda kv: _id_sort_key(kv[0]))
    )


def _range_issue(report: ValidationReport, code: str, message: str, ids: list[str]) -> None:
    if ids:
        report.add(Severity.ERROR, code, message, ids)


def _check_dishes(report: ValidationReport, data: ParsedDataset) -> None:
    dishes = data.dishes
    restaurant_ids = {r.id for r in data.restaurants}

    dupes = _duplicates([d.id for d in dishes])
    if dupes:
        report.add(Severity.ERROR, "duplicate_dish_ids", "dish ids must be unique", dupes)
    orphans = [d.id for d in dishes if d.restaurant_id not in restaurant_ids]
    if orphans:
        report.add(
            Severity.ERROR, "dish_restaurant_missing", "restaurant_id does not exist", orphans
        )

    per_restaurant = Counter(d.restaurant_id for d in dishes)
    wrong_size = [
        rid
        for rid in sorted(restaurant_ids)
        if per_restaurant.get(rid, 0) != EXPECTED_DISHES_PER_RESTAURANT
    ]
    if wrong_size:
        report.add(
            Severity.WARNING,
            "menu_size_unexpected",
            f"README says {EXPECTED_DISHES_PER_RESTAURANT} dishes per restaurant",
            wrong_size,
        )
    report.facts["dishes_per_restaurant"] = dict(sorted(Counter(per_restaurant.values()).items()))

    # Diet fields.
    valid_veg_types = {v.value for v in VegType}
    missing_veg = [d.id for d in dishes if d.veg_type is None]
    if missing_veg:
        report.add(
            Severity.WARNING,
            "veg_type_missing",
            "no veg_type: dish is offered to nonveg diets only",
            missing_veg,
        )
    bad_veg = [d.id for d in dishes if d.veg_type is not None and d.veg_type not in valid_veg_types]
    if bad_veg:
        report.add(
            Severity.ERROR, "invalid_veg_type", "veg_type must be veg, egg or nonveg", bad_veg
        )
    missing_jain = [d.id for d in dishes if d.jain_friendly is None]
    if missing_jain:
        report.add(
            Severity.WARNING,
            "jain_friendly_missing",
            "no jain_friendly: not offered to jain diets",
            missing_jain,
        )
    # A missing veg_type is reported above; only a KNOWN non-veg type contradicts jain.
    contradictory = [
        d.id
        for d in dishes
        if d.jain_friendly is True and d.veg_type is not None and d.veg_type != VegType.VEG
    ]
    if contradictory:
        report.add(
            Severity.ERROR,
            "jain_friendly_not_veg",
            "jain_friendly is true on a dish that is not veg; it will NOT be offered as jain",
            contradictory,
        )
    report.facts["veg_type"] = dict(
        sorted(Counter(d.veg_type or "<missing>" for d in dishes).items())
    )
    report.facts["jain_friendly"] = {
        str(k).lower(): v
        for k, v in sorted(Counter(d.jain_friendly for d in dishes).items(), key=str)
    }

    # Allergens.
    valid_allergens = {a.value for a in Allergen}
    missing_allergens = [d.id for d in dishes if d.allergens is None]
    if missing_allergens:
        report.add(
            Severity.WARNING,
            "allergens_missing",
            "no allergen list: treated as UNKNOWN (unsafe for anyone with allergies)",
            missing_allergens,
        )
    unknown_allergen = [d.id for d in dishes if d.allergens and set(d.allergens) - valid_allergens]
    if unknown_allergen:
        report.add(
            Severity.ERROR,
            "unknown_allergen_code",
            "allergen value not in the Allergen vocabulary",
            unknown_allergen,
        )
    repeated = [d.id for d in dishes if d.allergens and len(d.allergens) != len(set(d.allergens))]
    if repeated:
        report.add(
            Severity.WARNING, "repeated_allergen", "the same allergen is listed twice", repeated
        )
    report.facts["allergens"] = dict(
        sorted(Counter(a for d in dishes for a in (d.allergens or [])).items())
    )
    report.facts["allergen_list_sizes"] = dict(
        sorted(Counter(len(d.allergens or []) for d in dishes).items())
    )
    report.facts["dishes_declaring_no_allergens"] = sum(1 for d in dishes if d.allergens == [])

    # Numeric ranges.
    _range_issue(
        report,
        "non_positive_price",
        "price must be a positive number of rupees",
        [d.id for d in dishes if d.price <= 0],
    )
    _range_issue(
        report,
        "spice_level_out_of_range",
        "spice_level must be 0-5",
        [d.id for d in dishes if not SPICE_RANGE[0] <= d.spice_level <= SPICE_RANGE[1]],
    )
    _range_issue(
        report,
        "prep_minutes_out_of_range",
        "prep_minutes must be 1-180",
        [
            d.id
            for d in dishes
            if not PREP_MINUTES_RANGE[0] <= d.prep_minutes <= PREP_MINUTES_RANGE[1]
        ],
    )
    _range_issue(
        report,
        "dish_rating_out_of_range",
        "rating must be 0-5",
        [d.id for d in dishes if not RATING_RANGE[0] <= d.rating <= RATING_RANGE[1]],
    )
    zero_spice = [d.id for d in dishes if d.spice_level == 0]
    if zero_spice:
        report.add(
            Severity.INFO,
            "spice_level_zero",
            "README says spice_level is 1-5 but the data also uses 0 (read as 'not spicy')",
            zero_spice,
        )
    report.facts["spice_level"] = {
        str(k): v for k, v in sorted(Counter(d.spice_level for d in dishes).items())
    }
    report.facts["price_inr_range"] = [min(d.price for d in dishes), max(d.price for d in dishes)]
    report.facts["prep_minutes_range"] = [
        min(d.prep_minutes for d in dishes),
        max(d.prep_minutes for d in dishes),
    ]
    report.facts["dish_rating_range"] = [
        min(d.rating for d in dishes),
        max(d.rating for d in dishes),
    ]

    # Names.
    names_per_restaurant = Counter((d.restaurant_id, d.name) for d in dishes)
    repeated_names = sorted(
        f"{rid}:{name}" for (rid, name), n in names_per_restaurant.items() if n > 1
    )
    if repeated_names:
        report.add(
            Severity.INFO,
            "dish_name_repeated_in_menu",
            "the same dish name appears more than once on one menu (different ids and "
            "prices): always refer to dishes by id",
            repeated_names,
        )
    report.facts["distinct_dish_names"] = len({d.name for d in dishes})
    base_classes: dict[str, set[tuple[Any, ...]]] = defaultdict(set)
    for d in dishes:
        base, _variant = split_variant(d.name)
        base_classes[base].add((d.veg_type, d.jain_friendly, tuple(sorted(d.allergens or []))))
    report.facts["distinct_base_dishes"] = len(base_classes)
    inconsistent = sorted(base for base, classes in base_classes.items() if len(classes) > 1)
    if inconsistent:
        report.add(
            Severity.WARNING,
            "variant_classification_differs",
            "variants of one dish disagree on diet or allergens",
            inconsistent,
        )
    report.facts["dish_variants"] = dict(
        sorted(Counter(split_variant(d.name)[1] or "<none>" for d in dishes).items())
    )

    odd_text = [d.id for d in dishes if _has_suspicious_characters(d.name)]
    if odd_text:
        report.add(
            Severity.WARNING,
            "suspicious_characters_dish",
            "control characters or markup in dish names",
            odd_text,
        )
    injected = [d.id for d in dishes if find_injection_rules(d.name)]
    if injected:
        report.add(
            Severity.WARNING,
            "prompt_injection_suspected_dish",
            "dish name looks like an instruction",
            injected,
        )

    _audit_dish_names(report, dishes)


def _audit_dish_names(report: ValidationReport, dishes: list[RawDish]) -> None:
    """Compare dish names with their declared classification. Audit only."""
    nonveg_mismatch = [
        d.id
        for d in dishes
        if any(_word_in(d.name, w) for w in NAME_SUGGESTS_NONVEG) and d.veg_type != VegType.NONVEG
    ]
    if nonveg_mismatch:
        report.add(
            Severity.WARNING,
            "name_suggests_nonveg",
            "name mentions meat/fish but veg_type is not nonveg",
            nonveg_mismatch,
        )
    egg_mismatch = [
        d.id
        for d in dishes
        if any(_word_in(d.name, w) for w in NAME_SUGGESTS_EGG) and d.veg_type == VegType.VEG
    ]
    if egg_mismatch:
        report.add(
            Severity.WARNING,
            "name_suggests_egg",
            "name mentions egg but veg_type is veg",
            egg_mismatch,
        )
    undeclared = [
        d.id
        for d in dishes
        if any(
            _word_in(d.name, w) and a.value not in (d.allergens or [])
            for w, a in NAME_SUGGESTS_ALLERGEN.items()
        )
    ]
    if undeclared:
        report.add(
            Severity.WARNING,
            "name_suggests_undeclared_allergen",
            "name mentions an ingredient whose allergen is not declared",
            undeclared,
        )
    untracked = [
        d.id for d in dishes if any(_word_in(d.name, w) for w in NAME_MENTIONS_UNTRACKED_ALLERGEN)
    ]
    if untracked:
        report.add(
            Severity.WARNING,
            "name_mentions_untracked_allergen",
            "name mentions an allergen the dataset does not track (e.g. fish): the dish "
            "declares no such allergen because the vocabulary has none",
            untracked,
        )


def _check_intents(report: ValidationReport, data: ParsedDataset) -> None:
    intents = data.intents
    dupes = _duplicates([str(i.id) for i in intents])
    if dupes:
        report.add(Severity.ERROR, "duplicate_intent_ids", "intent ids must be unique", dupes)

    bad_diet, bad_allergen, bad_city, bad_expect_allergen = [], [], [], []
    for intent in intents:
        try:
            normalize_diet(intent.profile.diet)
        except ValueError:
            bad_diet.append(str(intent.id))
        allergens = normalize_allergens(intent.profile.allergens)
        if not allergens.can_be_fully_checked:
            bad_allergen.append(str(intent.id))
        try:
            normalize_city(intent.profile.city)
        except ValueError:
            bad_city.append(str(intent.id))
        expected = intent.expect.no_allergen
        if expected is not None and expected not in {a.value for a in Allergen}:
            bad_expect_allergen.append(str(intent.id))
    for ids, code, message in (
        (bad_diet, "intent_unknown_diet", "profile.diet is not a known diet"),
        (
            bad_allergen,
            "intent_unchecked_allergen",
            "profile.allergens contains a value we cannot check",
        ),
        (bad_city, "intent_unknown_city", "profile.city is not served"),
        (
            bad_expect_allergen,
            "intent_unknown_expected_allergen",
            "expect.no_allergen is not a known allergen",
        ),
    ):
        if ids:
            report.add(Severity.ERROR, code, message, ids)

    # Restaurants named in the request text must exist.
    names = {r.name for r in data.restaurants}
    unknown_refs = []
    for intent in intents:
        for mention in RESTAURANT_NAME_MENTION.findall(intent.text):
            if mention.strip() not in names:
                unknown_refs.append(f"{intent.id}:{mention.strip()}")
    if unknown_refs:
        report.add(
            Severity.WARNING,
            "intent_unknown_restaurant",
            "an intent names a restaurant that does not exist in restaurants.json",
            unknown_refs,
        )

    report.facts["intent_diets"] = dict(sorted(Counter(i.profile.diet for i in intents).items()))
    report.facts["intent_cities"] = dict(sorted(Counter(i.profile.city for i in intents).items()))
    report.facts["intent_allergens"] = dict(
        sorted(Counter(a for i in intents for a in i.profile.allergens).items())
    )
    report.facts["intent_expect_keys"] = dict(
        sorted(
            Counter(
                key
                for i in intents
                for key, value in i.expect.model_dump().items()
                if value is not None
            ).items()
        )
    )
    report.facts["intents_with_budget"] = [i.id for i in intents if i.profile.budget is not None]
    report.facts["distinct_intent_texts"] = len({i.text for i in intents})

    # Constraint-only feasibility: how many dishes satisfy the profile's hard
    # constraints (city, open restaurant, diet, allergens, unit price <=
    # max_total)? This ignores what the text asks for (cuisine, dish name),
    # so it is an upper bound used to spot impossible intents early.
    candidates = intent_constraint_candidates(data)
    report.facts["intent_constraint_candidates"] = {str(k): v for k, v in candidates.items()}
    zero = [str(k) for k, v in candidates.items() if v == 0]
    if zero:
        report.add(
            Severity.INFO,
            "intent_without_candidates",
            "no dish meets this intent's hard constraints at all",
            zero,
        )


def city_reference_points(restaurants: list[RawRestaurant]) -> dict[str, tuple[float, float]]:
    """Simulation policy for user locations: the mean of the restaurant
    coordinates in each city, rounded to 5 decimals (the dataset's precision).
    Derived from the data; not a real address."""
    by_city: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for r in restaurants:
        if r.lat is not None and r.lng is not None:
            by_city[r.city].append((r.lat, r.lng))
    return {
        city: (round(fmean(p[0] for p in points), 5), round(fmean(p[1] for p in points), 5))
        for city, points in sorted(by_city.items())
    }


def intent_constraint_candidates(data: ParsedDataset) -> dict[int, int]:
    restaurants = {r.id: r for r in data.restaurants}
    result: dict[int, int] = {}
    for intent in data.intents:
        try:
            diet = normalize_diet(intent.profile.diet)
            city = normalize_city(intent.profile.city)
        except ValueError:
            result[intent.id] = 0
            continue
        person = normalize_allergens(intent.profile.allergens)
        limit = intent.expect.max_total
        count = 0
        for dish in data.dishes:
            restaurant = restaurants.get(dish.restaurant_id)
            if (
                restaurant is None
                or restaurant.city != city.value
                or restaurant.is_open is not True
            ):
                continue
            veg_type = (
                VegType(dish.veg_type) if dish.veg_type in {v.value for v in VegType} else None
            )
            if not dish_suits_diet(diet, veg_type, dish.jain_friendly):
                continue
            dish_allergens = (
                frozenset(Allergen(a) for a in dish.allergens if a in {x.value for x in Allergen})
                if dish.allergens is not None
                else None
            )
            if not dish_is_allergen_safe(dish_allergens, person):
                continue
            if limit is not None and dish.price > limit:
                continue
            count += 1
        result[intent.id] = count
    return result


__all__ = [
    "Diet",
    "Issue",
    "ParsedDataset",
    "Severity",
    "ValidationReport",
    "ValidationResult",
    "city_reference_points",
    "intent_constraint_candidates",
    "split_variant",
    "validate_dataset",
]

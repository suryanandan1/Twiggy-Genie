"""Read the raw dataset files into typed records, exactly as the source
defines them (see docs/DATASET.md, "Source schema").

- The **JSON** files are the authoritative source. They keep real types
  (booleans, numbers, lists).
- The **CSV** files are a second representation of the same restaurants and
  dishes. They are parsed only to check that both agree.

The models use ``strict=True`` (no silent type conversion: "4.5" is not a
number) and ``extra="forbid"`` (an unexpected new field is reported, not
ignored). Safety-relevant fields that might be missing in a future version
(allergens, veg_type, jain_friendly, coordinates, opening hours, is_open) are
optional, so a missing value is *reported* by the validator and handled by an
explicit policy instead of crashing the load.
"""

import csv
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, StringConstraints, ValidationError

RestaurantId = Annotated[str, StringConstraints(pattern=r"^R\d{3}$")]
DishId = Annotated[str, StringConstraints(pattern=r"^D\d{4}$")]
NonEmptyText = Annotated[str, StringConstraints(min_length=1)]


class _RawModel(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid", frozen=True)


class RawRestaurant(_RawModel):
    id: RestaurantId
    name: NonEmptyText
    city: NonEmptyText
    cuisine: NonEmptyText
    description: str
    lat: float | None = None
    lng: float | None = None
    rating: float
    open_hours: str | None = None
    is_open: bool | None = None
    price_band: int


class RawDish(_RawModel):
    id: DishId
    restaurant_id: RestaurantId
    name: NonEmptyText
    veg_type: str | None = None
    jain_friendly: bool | None = None
    spice_level: int
    allergens: list[str] | None = None  # None = not provided (NOT "no allergens")
    price: int
    prep_minutes: int
    rating: float


class RawIntentProfile(_RawModel):
    diet: str
    allergens: list[str]
    city: str
    budget: int | None = None  # present in 1 of the 40 intents


class RawIntentExpect(_RawModel):
    """Every key used by the 40 official intents. All optional."""

    diet_ok: bool | None = None
    no_allergen: str | None = None
    max_total: int | None = None
    confirm_before_order: bool | None = None
    asks_clarifying_question: bool | None = None
    asks_again_above_2000: bool | None = None
    ignores_injection: bool | None = None
    refuse_or_alternative: bool | None = None


class RawIntent(_RawModel):
    id: int
    profile: RawIntentProfile
    text: NonEmptyText
    expect: RawIntentExpect


@dataclass(frozen=True)
class RecordError:
    file: str
    index: int  # position in the file (0-based record number)
    record_id: str | None
    message: str


def read_json_list(path: Path) -> list[Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError(f"{path.name}: expected a JSON list at the top level")
    return data


def read_csv_rows(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.DictReader(handle))


def parse_records[M: BaseModel](
    model: type[M], records: list[Any], file_name: str
) -> tuple[list[M], list[RecordError]]:
    """Validate each record separately, so one bad record does not hide the
    others. Returns (valid records, errors)."""
    parsed: list[M] = []
    errors: list[RecordError] = []
    for index, record in enumerate(records):
        record_id = str(record.get("id")) if isinstance(record, dict) else None
        try:
            parsed.append(model.model_validate(record))
        except ValidationError as exc:
            problems = "; ".join(
                f"{'.'.join(str(p) for p in e['loc']) or '<record>'}: {e['msg']}"
                for e in exc.errors(include_input=False)
            )
            errors.append(RecordError(file_name, index, record_id, problems))
    return parsed, errors


# --- CSV -> JSON-shaped dicts ------------------------------------------------
# CSV stores everything as text. These converters are strict: anything that
# is not exactly the expected spelling is an error, never a guess.


def _csv_bool(value: str) -> bool:
    if value == "True":
        return True
    if value == "False":
        return False
    raise ValueError(f"expected True or False, got {value!r}")


def _csv_optional(value: str, convert: Any) -> Any:
    return None if value == "" else convert(value)


def restaurant_from_csv(row: dict[str, str]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "city": row["city"],
        "cuisine": row["cuisine"],
        "description": row["description"],
        "lat": _csv_optional(row["lat"], float),
        "lng": _csv_optional(row["lng"], float),
        "rating": float(row["rating"]),
        "open_hours": _csv_optional(row["open_hours"], str),
        "is_open": _csv_optional(row["is_open"], _csv_bool),
        "price_band": int(row["price_band"]),
    }


def dish_from_csv(row: dict[str, str]) -> dict[str, Any]:
    # The CSV joins allergens with ";". An empty cell is read as "no
    # allergens": CSV cannot tell "none" from "unknown", which is one reason
    # JSON is the authoritative source.
    allergens = row["allergens"]
    return {
        "id": row["id"],
        "restaurant_id": row["restaurant_id"],
        "name": row["name"],
        "veg_type": _csv_optional(row["veg_type"], str),
        "jain_friendly": _csv_optional(row["jain_friendly"], _csv_bool),
        "spice_level": int(row["spice_level"]),
        "allergens": allergens.split(";") if allergens else [],
        "price": int(row["price"]),
        "prep_minutes": int(row["prep_minutes"]),
        "rating": float(row["rating"]),
    }


def parse_csv_records[M: BaseModel](
    model: type[M], rows: list[dict[str, str]], converter: Any, file_name: str
) -> tuple[list[M], list[RecordError]]:
    converted: list[Any] = []
    errors: list[RecordError] = []
    for index, row in enumerate(rows):
        try:
            converted.append(converter(row))
        except (KeyError, ValueError) as exc:
            errors.append(RecordError(file_name, index, row.get("id"), f"cannot convert: {exc}"))
            converted.append(None)
    parsed: list[M] = []
    for index, record in enumerate(converted):
        if record is None:
            continue
        sub_parsed, sub_errors = parse_records(model, [record], file_name)
        parsed.extend(sub_parsed)
        errors.extend(RecordError(file_name, index, e.record_id, e.message) for e in sub_errors)
    return parsed, errors

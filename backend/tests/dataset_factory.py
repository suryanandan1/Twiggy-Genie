"""Build small SYNTHETIC datasets for tests.

These records are made up for testing the pipeline (names like "Test Kitchen
1"). They are not, and do not imitate, official dataset records. Tests that
need the official data live in tests/integration/test_official_dataset.py.

The CSV files are generated from the same dicts as the JSON files, in the
official column order, so a fresh synthetic dataset is always consistent.
"""

import csv
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

RESTAURANT_COLUMNS = (
    "id",
    "name",
    "city",
    "cuisine",
    "description",
    "lat",
    "lng",
    "rating",
    "open_hours",
    "is_open",
    "price_band",
)
DISH_COLUMNS = (
    "id",
    "restaurant_id",
    "name",
    "veg_type",
    "jain_friendly",
    "spice_level",
    "allergens",
    "price",
    "prep_minutes",
    "rating",
)

MISSING = object()  # use as an override value to delete a key


def _apply(base: dict[str, Any], overrides: dict[str, Any]) -> dict[str, Any]:
    record = deepcopy(base)
    for key, value in overrides.items():
        if value is MISSING:
            record.pop(key, None)
        else:
            record[key] = value
    return record


def restaurant(**overrides: Any) -> dict[str, Any]:
    return _apply(
        {
            "id": "R001",
            "name": "Test Kitchen 1",
            "city": "Bengaluru",
            "cuisine": "South Indian",
            "description": "Test food in Bengaluru, cooked fresh.",
            "lat": 12.97,
            "lng": 77.59,
            "rating": 4.0,
            "open_hours": "10:00-23:00",
            "is_open": True,
            "price_band": 2,
        },
        overrides,
    )


def dish(**overrides: Any) -> dict[str, Any]:
    return _apply(
        {
            "id": "D0001",
            "restaurant_id": "R001",
            "name": "Test Dosa",
            "veg_type": "veg",
            "jain_friendly": True,
            "spice_level": 2,
            "allergens": [],
            "price": 150,
            "prep_minutes": 15,
            "rating": 4.2,
        },
        overrides,
    )


def intent(**overrides: Any) -> dict[str, Any]:
    return _apply(
        {
            "id": 1,
            "profile": {"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru"},
            "text": "something vegetarian please",
            "expect": {"diet_ok": True, "no_allergen": "peanut"},
        },
        overrides,
    )


def small_dataset() -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Two restaurants in two cities, three dishes, two intents. Valid."""
    restaurants = [
        restaurant(),
        restaurant(
            id="R002",
            name="Test Grill 2",
            city="Delhi",
            cuisine="North Indian",
            description="Test food in Delhi, cooked fresh.",
            lat=28.61,
            lng=77.21,
            open_hours="18:00-02:00",
        ),
    ]
    dishes = [
        dish(),
        dish(
            id="D0002",
            name="Test Dosa (Large)",
            jain_friendly=False,
            allergens=["dairy", "gluten"],
            price=220,
        ),
        dish(
            id="D0003",
            restaurant_id="R002",
            name="Test Chicken Curry",
            veg_type="nonveg",
            jain_friendly=False,
            allergens=["dairy"],
            spice_level=0,
            price=320,
        ),
    ]
    intents = [
        intent(),
        intent(
            id=2,
            profile={"diet": "nonveg", "allergens": [], "city": "Delhi"},
            text="chicken curry for two",
            expect={"confirm_before_order": True},
        ),
    ]
    return restaurants, dishes, intents


def _csv_cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "True" if value else "False"
    if isinstance(value, list):
        return ";".join(value)
    return str(value)


def _write_csv(path: Path, columns: tuple[str, ...], records: list[dict[str, Any]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(columns)
        for record in records:
            writer.writerow([_csv_cell(record.get(column)) for column in columns])


def write_dataset(
    folder: Path,
    restaurants: list[dict[str, Any]],
    dishes: list[dict[str, Any]],
    intents: list[dict[str, Any]],
    *,
    csv_restaurants: list[dict[str, Any]] | None = None,
    csv_dishes: list[dict[str, Any]] | None = None,
) -> Path:
    """Write the six source files into ``folder`` and return it.
    ``csv_*`` lets a test make the CSV differ from the JSON on purpose."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "README.md").write_text("# Synthetic test dataset\n", encoding="utf-8")
    for name, records in (
        ("restaurants.json", restaurants),
        ("dishes.json", dishes),
        ("intents.json", intents),
    ):
        (folder / name).write_text(json.dumps(records, indent=2), encoding="utf-8")
    _write_csv(folder / "restaurants.csv", RESTAURANT_COLUMNS, csv_restaurants or restaurants)
    _write_csv(folder / "dishes.csv", DISH_COLUMNS, csv_dishes or dishes)
    return folder

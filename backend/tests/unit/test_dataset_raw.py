"""Strict parsing of raw records (JSON and CSV)."""

import pytest

from app.dataset.raw import (
    RawDish,
    RawRestaurant,
    dish_from_csv,
    parse_csv_records,
    parse_records,
    restaurant_from_csv,
)
from tests.dataset_factory import MISSING, dish, restaurant


def test_valid_records_parse() -> None:
    parsed, errors = parse_records(RawRestaurant, [restaurant()], "restaurants.json")
    assert errors == []
    assert parsed[0].id == "R001"


@pytest.mark.parametrize(
    "overrides",
    [
        {"price": "150"},  # number given as text
        {"price": 150.5},  # float where an integer is required
        {"jain_friendly": "True"},  # boolean given as text
        {"jain_friendly": 1},
        {"allergens": "peanut"},  # list given as a string
        {"id": "X1"},  # id does not match D0000
        {"restaurant_id": "R1"},
        {"name": ""},
        {"secret_field": "surprise"},  # unexpected extra field
        {"price": MISSING},  # required field missing
    ],
)
def test_strict_dish_schema_rejects_bad_values(overrides: dict[str, object]) -> None:
    parsed, errors = parse_records(RawDish, [dish(**overrides)], "dishes.json")
    assert parsed == []
    assert len(errors) == 1
    assert errors[0].record_id == dish(**overrides).get("id")


def test_one_bad_record_does_not_hide_the_others() -> None:
    records = [dish(), dish(id="D0002", price="x"), dish(id="D0003", spice_level=None)]
    parsed, errors = parse_records(RawDish, records, "dishes.json")
    assert [d.id for d in parsed] == ["D0001"]
    assert [e.record_id for e in errors] == ["D0002", "D0003"]


def test_missing_safety_fields_load_as_none_not_as_safe_defaults() -> None:
    parsed, errors = parse_records(
        RawDish, [dish(allergens=MISSING, veg_type=MISSING, jain_friendly=MISSING)], "d"
    )
    assert errors == []
    assert parsed[0].allergens is None  # unknown, NOT "no allergens"
    assert parsed[0].veg_type is None
    assert parsed[0].jain_friendly is None


def test_non_dict_record_is_reported() -> None:
    parsed, errors = parse_records(RawDish, ["not a record"], "dishes.json")
    assert parsed == []
    assert errors[0].record_id is None


def test_validation_errors_do_not_echo_input_values() -> None:
    _, errors = parse_records(RawDish, [dish(name=["<script>alert(1)</script>"])], "d")
    assert "<script>" not in errors[0].message


# --- CSV -----------------------------------------------------------------------


def _csv_dish(**overrides: str) -> dict[str, str]:
    row = {
        "id": "D0001",
        "restaurant_id": "R001",
        "name": "Test Dosa",
        "veg_type": "veg",
        "jain_friendly": "True",
        "spice_level": "2",
        "allergens": "dairy;gluten",
        "price": "150",
        "prep_minutes": "15",
        "rating": "4.2",
    }
    row.update(overrides)
    return row


def test_csv_dish_converts_types() -> None:
    converted = dish_from_csv(_csv_dish())
    assert converted["jain_friendly"] is True
    assert converted["allergens"] == ["dairy", "gluten"]
    assert converted["price"] == 150


def test_csv_empty_allergen_cell_means_empty_list() -> None:
    assert dish_from_csv(_csv_dish(allergens=""))["allergens"] == []


@pytest.mark.parametrize("value", ["true", "yes", "1", "TRUE"])
def test_csv_booleans_must_be_exact(value: str) -> None:
    with pytest.raises(ValueError, match="True or False"):
        dish_from_csv(_csv_dish(jain_friendly=value))


def test_csv_bad_rows_are_reported_not_skipped_silently() -> None:
    rows = [_csv_dish(), _csv_dish(id="D0002", price="abc")]
    parsed, errors = parse_csv_records(RawDish, rows, dish_from_csv, "dishes.csv")
    assert [d.id for d in parsed] == ["D0001"]
    assert errors[0].record_id == "D0002"
    assert errors[0].index == 1


def test_csv_restaurant_empty_coordinates_become_none() -> None:
    row = {k: str(v) for k, v in restaurant().items()}
    row.update(lat="", lng="", open_hours="", is_open="")
    converted = restaurant_from_csv(row)
    assert converted["lat"] is None
    assert converted["open_hours"] is None
    assert converted["is_open"] is None

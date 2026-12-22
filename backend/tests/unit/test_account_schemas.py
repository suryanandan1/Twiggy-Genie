"""Input validation for registration, profile updates and eval tokens.

These run without a database: everything here is decided by the request
schemas (app/schemas/*.py) before any service code runs.
"""

from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from app.domain.dietary import Allergen, Diet
from app.domain.geography import City
from app.schemas.auth import RegisterRequest
from app.schemas.eval import EvalTokenRequest
from app.schemas.profile import AddressIn, ProfileUpdate
from tests.api_support import GOOD_PASSWORD


def _eval(**overrides: Any) -> EvalTokenRequest:
    body: dict[str, Any] = {"diet": "veg", "allergens": [], "city": "Delhi", "budget": None}
    body.update(overrides)
    return EvalTokenRequest.model_validate(body)


def _messages(error: ValidationError) -> str:
    return " | ".join(f"{e['loc']}: {e['msg']}" for e in error.errors())


# --- diet -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("veg", Diet.VEG),
        ("jain", Diet.JAIN),
        ("eggetarian", Diet.EGGETARIAN),
        ("nonveg", Diet.NONVEG),
        ("Vegetarian", Diet.VEG),
        (" NON-VEG ", Diet.NONVEG),
        ("non vegetarian", Diet.NONVEG),
    ],
)
def test_all_four_diets_and_their_synonyms(given: str, expected: Diet) -> None:
    assert _eval(diet=given).diet is expected


@pytest.mark.parametrize("diet", ["vegan", "pescatarian", "", "veg; drop table users", 1, None])
def test_unsupported_or_unknown_diets_are_refused(diet: Any) -> None:
    with pytest.raises(ValidationError) as caught:
        _eval(diet=diet)
    assert "diet" in _messages(caught.value)


def test_vegan_is_refused_with_an_explanation() -> None:
    with pytest.raises(ValidationError, match="vegan is not supported"):
        _eval(diet="vegan")


# --- city -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [
        ("Gurugram", City.DELHI),
        ("gurgaon", City.DELHI),
        ("Noida", City.DELHI),
        ("Bangalore", City.BENGALURU),
        ("bombay", City.MUMBAI),
        ("PUNE", City.PUNE),
    ],
)
def test_city_aliases_resolve_to_dataset_cities(given: str, expected: City) -> None:
    assert _eval(city=given).city is expected


@pytest.mark.parametrize("city", ["Kolkata", "Atlantis", "", "x" * 61, 42, None])
def test_cities_outside_the_dataset_are_refused(city: Any) -> None:
    with pytest.raises(ValidationError) as caught:
        _eval(city=city)
    assert "city" in _messages(caught.value)


def test_error_message_does_not_echo_the_submitted_value() -> None:
    with pytest.raises(ValidationError) as caught:
        _eval(city="<script>alert(1)</script>", diet="<b>evil</b>")
    assert "script" not in _messages(caught.value)
    assert "evil" not in _messages(caught.value)


# --- allergens --------------------------------------------------------------


def test_allergen_words_are_accepted_and_kept_for_normalisation() -> None:
    assert _eval(allergens=[" Peanuts ", "milk", "fish"]).allergens == ["Peanuts", "milk", "fish"]


@pytest.mark.parametrize("words", [["penauts"], ["peanut", "unicorn"], ["  "], [""], [1]])
def test_unknown_allergen_words_are_refused_not_guessed(words: list[Any]) -> None:
    with pytest.raises(ValidationError) as caught:
        _eval(allergens=words)
    assert "allergens" in _messages(caught.value)


def test_unknown_allergen_error_names_the_position_not_the_word() -> None:
    with pytest.raises(ValidationError) as caught:
        _eval(allergens=["peanut", "secretword"])
    text = _messages(caught.value)
    assert "position 1" in text
    assert "secretword" not in text


def test_allergen_list_length_is_capped() -> None:
    with pytest.raises(ValidationError):
        _eval(allergens=["peanut"] * 21)


def test_allergens_default_to_none() -> None:
    request = EvalTokenRequest.model_validate({"diet": "veg", "city": "Delhi"})
    assert request.allergens == []
    assert request.budget is None


# --- budget -----------------------------------------------------------------


@pytest.mark.parametrize(
    ("given", "expected"),
    [(500, Decimal(500)), (499.5, Decimal("499.5")), (0.01, Decimal("0.01")), (100000, 100000)],
)
def test_valid_budgets(given: Any, expected: Decimal) -> None:
    assert _eval(budget=given).budget == expected


@pytest.mark.parametrize(
    "budget",
    [
        0,
        -1,
        -0.5,
        100_000.01,
        1_000_000,
        1.234,
        "500",
        "abc",
        True,
        False,
        float("nan"),
        float("inf"),
        [500],
    ],
)
def test_invalid_budgets_are_refused(budget: Any) -> None:
    with pytest.raises(ValidationError) as caught:
        _eval(budget=budget)
    assert "budget" in _messages(caught.value)


# --- unknown fields ---------------------------------------------------------


@pytest.mark.parametrize("field", ["user_id", "allergies", "is_admin", "account_type"])
def test_eval_request_refuses_unknown_fields(field: str) -> None:
    with pytest.raises(ValidationError, match="Extra inputs are not permitted"):
        _eval(**{field: "x"})


# --- registration -----------------------------------------------------------


def _register(**overrides: Any) -> RegisterRequest:
    body: dict[str, Any] = {"name": "Asha", "email": "asha@example.com", "password": GOOD_PASSWORD}
    body.update(overrides)
    return RegisterRequest.model_validate(body)


def test_email_is_trimmed_and_lowercased() -> None:
    assert _register(email="  Asha.Rao+food@Example.COM ").email == "asha.rao+food@example.com"


@pytest.mark.parametrize(
    "email",
    ["", "asha", "asha@", "@example.com", "asha@example", "a b@example.com", "x" * 250 + "@a.in"],
)
def test_invalid_emails_are_refused(email: str) -> None:
    with pytest.raises(ValidationError):
        _register(email=email)


@pytest.mark.parametrize(
    "password",
    ["short", "1234567", "x" * 129, "password123", "PASSWORD1", "aaaaaaaaaaaa", "ababababab"],
)
def test_weak_passwords_are_refused(password: str) -> None:
    with pytest.raises(ValidationError):
        _register(password=password)


def test_password_containing_the_email_name_is_refused() -> None:
    with pytest.raises(ValidationError, match="must not contain your email"):
        _register(email="ashwini@example.com", password="Ashwini-2026-food!")


def test_password_is_not_stripped() -> None:
    assert _register(password="  spaced passphrase  ").password == "  spaced passphrase  "


@pytest.mark.parametrize("name", ["", "   ", "x" * 101, "Asha\nRao", "Asha\x00", "A\u202eB"])
def test_invalid_names_are_refused(name: str) -> None:
    with pytest.raises(ValidationError):
        _register(name=name)


def test_indic_names_with_zero_width_joiners_are_allowed() -> None:
    assert _register(name="  क्\u200dष  ").name == "क्\u200dष"


def test_register_address_needs_a_city() -> None:
    with pytest.raises(ValidationError, match="an address needs a city"):
        _register(address={"line1": "12 MG Road"})


def test_register_refuses_privilege_fields() -> None:
    for field in ("account_type", "is_active", "token_version", "id"):
        with pytest.raises(ValidationError, match="Extra inputs"):
            _register(**{field: "x"})


# --- profile updates --------------------------------------------------------


def test_profile_update_records_which_fields_were_sent() -> None:
    update = ProfileUpdate.model_validate({"default_budget": None, "diet": "jain"})
    assert update.model_fields_set == {"default_budget", "diet"}


def test_empty_profile_update_is_refused() -> None:
    with pytest.raises(ValidationError, match="at least one field"):
        ProfileUpdate.model_validate({})


@pytest.mark.parametrize("field", ["name", "diet", "allergens", "city"])
def test_required_profile_fields_cannot_be_nulled(field: str) -> None:
    with pytest.raises(ValidationError, match=f"{field} cannot be null"):
        ProfileUpdate.model_validate({field: None})


@pytest.mark.parametrize("field", ["user_id", "email", "password", "account_type"])
def test_profile_update_refuses_identity_fields(field: str) -> None:
    with pytest.raises(ValidationError, match="Extra inputs"):
        ProfileUpdate.model_validate({field: "x", "diet": "veg"})


def test_allergen_synonyms_survive_to_the_service() -> None:
    update = ProfileUpdate.model_validate({"allergens": ["groundnut", "Milk"]})
    assert update.allergens == ["groundnut", "Milk"]
    assert Allergen.PEANUT  # canonicalisation itself is tested in test_dietary.py


# --- addresses --------------------------------------------------------------


def test_address_with_both_coordinates() -> None:
    address = AddressIn.model_validate({"line1": " 12 MG Road ", "lat": 12.97, "lng": 77.6})
    assert (address.line1, address.label, address.lat) == ("12 MG Road", "Home", 12.97)


@pytest.mark.parametrize(
    "extra",
    [
        {"lat": 12.9},
        {"lng": 77.6},
        {"lat": 91, "lng": 0},
        {"lat": 0, "lng": 181},
        {"lat": float("nan"), "lng": 1},
        {"pincode": "56001"},
        {"pincode": "056001"},
        {"pincode": "ABCDEF"},
        {"line2": "x" * 201},
        {"label": ""},
        {"city": "Delhi"},
    ],
)
def test_invalid_addresses_are_refused(extra: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        AddressIn.model_validate({"line1": "12 MG Road", **extra})


def test_valid_pincode() -> None:
    assert AddressIn.model_validate({"line1": "x", "pincode": " 560001 "}).pincode == "560001"

"""Reusable validated input fields for the accounts API.

Each field turns what a person (or an evaluation harness) typed into one
canonical value, or fails with a clear 422 error. The rules come from
app/domain (the same tables the dataset pipeline uses), so "peanuts" means
the same thing everywhere.

Error messages never repeat the submitted value (docs/API_CONTRACT.md):
they say which field and what is allowed instead.
"""

import math
import re
import unicodedata
from decimal import Decimal, InvalidOperation
from typing import Annotated, Any

from pydantic import AfterValidator, BeforeValidator, Field, StringConstraints

from app.domain.dietary import (
    Allergen,
    Diet,
    UnsupportedDietError,
    normalize_allergens,
    normalize_diet,
)
from app.domain.geography import City, normalize_city

MAX_ALLERGENS = 20
MAX_BUDGET_RUPEES = 100_000  # same bound as the database CHECK (₹1,00,000)

_DIET_HELP = "Use one of: veg, jain, eggetarian, nonveg."
_ALLERGEN_HELP = (
    "Known allergens: " + ", ".join(a.value for a in Allergen) + ". Everyday words such as "
    "'peanuts', 'milk' or 'nuts' also work. Fish, sesame and similar allergies are accepted "
    "but cannot be checked against the menu data."
)
_SERVED_CITIES = ", ".join(c.value for c in City)
_CITY_HELP = f"Served cities: {_SERVED_CITIES} (Gurugram, Gurgaon and Noida are served from Delhi)."

# The WHATWG HTML definition of a valid e-mail address: the rule browsers use
# for <input type="email">. Simple, well known, no extra dependency.
_EMAIL_RE = re.compile(
    r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?"
    r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?)+$"
)


def _parse_diet(value: Any) -> Diet:
    if isinstance(value, Diet):
        return value
    if not isinstance(value, str):
        raise ValueError(f"diet must be a string. {_DIET_HELP}")
    try:
        return normalize_diet(value)
    except UnsupportedDietError:
        raise ValueError(
            f"vegan is not supported: the menu data cannot show which dishes are vegan. "
            f"{_DIET_HELP}"
        ) from None
    except ValueError:
        raise ValueError(f"Unknown diet. {_DIET_HELP}") from None


def _parse_city(value: Any) -> City:
    if isinstance(value, City):
        return value
    if not isinstance(value, str) or len(value) > 60:
        raise ValueError(f"city must be a city name. {_CITY_HELP}")
    try:
        return normalize_city(value)
    except ValueError:
        raise ValueError(f"This city is not served. {_CITY_HELP}") from None


def _check_allergens(words: list[str]) -> list[str]:
    result = normalize_allergens(words)
    if result.unrecognized:
        positions = ", ".join(str(words.index(w)) for w in result.unrecognized)
        raise ValueError(f"Unrecognised allergen at position {positions}. {_ALLERGEN_HELP}")
    return words


def _parse_budget(value: Any) -> Decimal:
    """Accept a JSON number of rupees; refuse strings and booleans."""
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        raise ValueError("must be a number of rupees, e.g. 500 or 499.50")
    if isinstance(value, float):
        if not math.isfinite(value):
            raise ValueError("must be a finite number")
        return Decimal(repr(value))  # 499.99 -> Decimal("499.99"), not 499.98999...
    return Decimal(value)


# Zero-width (non-)joiners are legitimate inside Indic-script names.
_ALLOWED_FORMAT_CHARACTERS = frozenset({"\u200c", "\u200d"})


def reject_control_characters(value: str) -> str:
    """Refuse invisible control characters (newlines, NUL, RTL overrides...)."""
    for ch in value:
        if unicodedata.category(ch).startswith("C") and ch not in _ALLOWED_FORMAT_CHARACTERS:
            raise ValueError("must not contain control characters")
    return value


def _check_email(value: str) -> str:
    if not _EMAIL_RE.fullmatch(value):
        raise ValueError("is not a valid email address")
    return value.lower()


DietIn = Annotated[Diet, BeforeValidator(_parse_diet)]
CityIn = Annotated[City, BeforeValidator(_parse_city)]
AllergenWord = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
AllergensIn = Annotated[
    list[AllergenWord], Field(max_length=MAX_ALLERGENS), AfterValidator(_check_allergens)
]
BudgetIn = Annotated[
    Decimal,
    BeforeValidator(_parse_budget),
    Field(gt=0, le=MAX_BUDGET_RUPEES, decimal_places=2),
]
NameIn = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100),
    AfterValidator(reject_control_characters),
]
EmailIn = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=3, max_length=254),
    AfterValidator(_check_email),
]


# --- Query-string versions (values arrive as text) ---------------------------


_PLAIN_RUPEES_RE = re.compile(r"[0-9]{1,7}(\.[0-9]{1,2})?")


def _parse_query_price(value: Any) -> Decimal:
    """Like _parse_budget, but a query string is text: "299.50" is fine.
    Only plain decimals: no exponents ("1e3"), signs, NaN or Infinity."""
    if isinstance(value, str):
        text = value.strip()
        if not _PLAIN_RUPEES_RE.fullmatch(text):
            raise ValueError("must be a number of rupees, e.g. 300 or 299.50")
        try:
            return Decimal(text)
        except InvalidOperation:  # pragma: no cover - the pattern already ensures a number
            raise ValueError("must be a number of rupees, e.g. 300 or 299.50") from None
    return _parse_budget(value)


def _split_commas(value: Any) -> Any:
    """Accept ?x=a&x=b and ?x=a,b (and a mix). Empty parts are ignored."""
    items = [value] if isinstance(value, str) else value
    if not isinstance(items, list):
        return value
    parts: list[Any] = []
    for item in items:
        if isinstance(item, str):
            parts.extend(part for part in item.split(",") if part.strip())
        else:
            parts.append(item)
    return parts


PriceQuery = Annotated[
    Decimal,
    BeforeValidator(_parse_query_price),
    Field(gt=0, le=MAX_BUDGET_RUPEES, decimal_places=2),
]
AllergensQuery = Annotated[
    list[AllergenWord],
    BeforeValidator(_split_commas),
    Field(max_length=MAX_ALLERGENS),
    AfterValidator(_check_allergens),
]

# Passwords are NOT stripped: spaces may be part of a passphrase.
PasswordIn = Annotated[str, StringConstraints(min_length=8, max_length=128)]

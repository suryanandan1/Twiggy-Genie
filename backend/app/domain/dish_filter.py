"""Does ONE dish satisfy a set of search criteria? And if not, why not?

Every filter is checked against the same dish. That is the rule that keeps
search honest: a restaurant matches "veg, no peanuts, under ₹300, within
40 minutes" only if ONE of its dishes is all of those at once, never because
dish A is cheap and dish B is peanut-free.

``dish_rejection_reasons`` returns a list of short reason codes; an empty
list means the dish matches. The same function is used to filter search
results and to explain, on a menu, why a dish is not suitable. It reuses
the safety rules of app/domain/dietary.py, so the result can never be more
permissive than them:

- diet: ``dish_suits_diet`` (P09: unknown veg_type -> nonveg only, P10);
- allergens: ``dish_is_allergen_safe``. A dish with an unknown allergen
  list is never safe for someone with allergies (P08), and nothing is
  confirmed safe for allergies the data cannot track, such as fish (P12).

Reason codes: ``unavailable``, ``diet``, ``veg_type``, ``allergen:<code>``,
``allergens_unknown``, ``allergen_unverifiable:<word>``, ``price``,
``spice_too_low``, ``spice_too_high``, ``dish_rating``, ``eta``,
``eta_unknown``, ``name``.
"""

import re
from dataclasses import dataclass, field
from typing import Protocol

from app.domain.dietary import (
    Allergen,
    Diet,
    NormalizedAllergens,
    VegType,
    dish_is_allergen_safe,
    dish_suits_diet,
)

# Words that carry no meaning in a food search ("chinese food for me").
STOPWORDS = frozenset(
    {"a", "an", "and", "any", "dish", "dishes", "food", "for", "i", "in", "me", "of",
     "or", "order", "please", "some", "something", "the", "to", "want", "with"}
)  # fmt: skip
MAX_QUERY_TOKENS = 8
_WORD = re.compile(r"[a-z0-9]+")


class DishFacts(Protocol):
    """What the filter needs to know about a dish (the Dish model has it all)."""

    name: str
    veg_type: VegType | None
    jain_friendly: bool | None
    spice_level: int
    price_paise: int
    rating: float
    is_available: bool

    @property
    def allergens(self) -> set[Allergen] | None: ...


def search_tokens(query: str | None) -> tuple[str, ...]:
    """Lower-case words of a search text, without stopwords or duplicates."""
    if not query:
        return ()
    words = [w for w in _WORD.findall(query.lower()) if w not in STOPWORDS]
    return tuple(dict.fromkeys(words))[:MAX_QUERY_TOKENS]


def _token_matches(token: str, words: list[str]) -> bool:
    # Prefix match ("chick" finds "chicken"), and a plural "biryanis" also
    # finds "biryani".
    stem = token[:-1] if len(token) > 3 and token.endswith("s") else token
    return any(word.startswith(token) or word.startswith(stem) for word in words)


def text_matches(tokens: tuple[str, ...], text: str) -> bool:
    """True when EVERY token appears (as a word prefix) somewhere in ``text``."""
    if not tokens:
        return True
    words = _WORD.findall(text.lower())
    return all(_token_matches(token, words) for token in tokens)


@dataclass(frozen=True)
class DishCriteria:
    diet: Diet | None = None
    veg_types: frozenset[VegType] | None = None
    excluded_allergens: frozenset[Allergen] = frozenset()
    # Real allergies the data cannot check (fish, sesame, ...): P12.
    unverifiable_allergens: frozenset[str] = frozenset()
    max_price_paise: int | None = None
    min_dish_rating: float | None = None
    min_spice: int | None = None
    max_spice: int | None = None
    max_eta_minutes: int | None = None
    name_tokens: tuple[str, ...] = field(default=())
    include_unavailable: bool = False


def dish_rejection_reasons(
    dish: DishFacts,
    criteria: DishCriteria,
    *,
    eta_minutes: int | None = None,
    searchable_text: str | None = None,
) -> list[str]:
    """Why ``dish`` does not match ``criteria`` ([] = it matches).

    ``searchable_text`` is what the name search looks in; by default the
    dish name. Searches pass "dish name + cuisine", so "chinese noodles"
    finds noodles at Chinese restaurants. (Restaurant search matches a
    restaurant's own name separately: catalog_service._find_matches.)
    """
    reasons: list[str] = []
    if not criteria.include_unavailable and not dish.is_available:
        reasons.append("unavailable")
    if criteria.diet is not None and not dish_suits_diet(
        criteria.diet, dish.veg_type, dish.jain_friendly
    ):
        reasons.append("diet")
    if criteria.veg_types is not None and dish.veg_type not in criteria.veg_types:
        reasons.append("veg_type")
    reasons.extend(_allergen_reasons(dish, criteria))
    if criteria.max_price_paise is not None and dish.price_paise > criteria.max_price_paise:
        reasons.append("price")
    if criteria.min_spice is not None and dish.spice_level < criteria.min_spice:
        reasons.append("spice_too_low")
    if criteria.max_spice is not None and dish.spice_level > criteria.max_spice:
        reasons.append("spice_too_high")
    if criteria.min_dish_rating is not None and dish.rating < criteria.min_dish_rating:
        reasons.append("dish_rating")
    if criteria.max_eta_minutes is not None:
        if eta_minutes is None:
            reasons.append("eta_unknown")  # fail closed: cannot prove it is fast enough
        elif eta_minutes > criteria.max_eta_minutes:
            reasons.append("eta")
    if not text_matches(criteria.name_tokens, searchable_text or dish.name):
        reasons.append("name")
    return reasons


def _allergen_reasons(dish: DishFacts, criteria: DishCriteria) -> list[str]:
    person = NormalizedAllergens(
        canonical=criteria.excluded_allergens, unsupported=criteria.unverifiable_allergens
    )
    allergens = dish.allergens
    if dish_is_allergen_safe(frozenset(allergens) if allergens is not None else None, person):
        return []
    reasons = [f"allergen_unverifiable:{word}" for word in sorted(person.unsupported)]
    if person.canonical:
        if allergens is None:
            reasons.append("allergens_unknown")
        else:
            reasons.extend(f"allergen:{a.value}" for a in sorted(allergens & person.canonical))
    return reasons

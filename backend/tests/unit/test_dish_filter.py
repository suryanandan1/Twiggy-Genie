"""One dish against one set of criteria (app/domain/dish_filter.py)."""

import itertools
from dataclasses import dataclass, field

import pytest

from app.domain.dietary import (
    Allergen,
    Diet,
    VegType,
    dish_is_allergen_safe,
    dish_suits_diet,
    normalize_allergens,
)
from app.domain.dish_filter import (
    DishCriteria,
    dish_rejection_reasons,
    search_tokens,
    text_matches,
)

A = Allergen


@dataclass
class FakeDish:
    name: str = "Paneer Tikka"
    veg_type: VegType | None = VegType.VEG
    jain_friendly: bool | None = False
    spice_level: int = 3
    price_paise: int = 25000
    rating: float = 4.2
    is_available: bool = True
    allergen_set: set[Allergen] | None = field(default_factory=lambda: {A.DAIRY})

    @property
    def allergens(self) -> set[Allergen] | None:
        return self.allergen_set


def reasons(dish: FakeDish, eta: int | None = 30, text: str | None = None, **criteria) -> list[str]:  # type: ignore[no-untyped-def]
    return dish_rejection_reasons(
        dish, DishCriteria(**criteria), eta_minutes=eta, searchable_text=text
    )


def test_no_criteria_matches_an_available_dish() -> None:
    assert reasons(FakeDish()) == []


def test_unavailable_dish_is_rejected_unless_asked_for() -> None:
    dish = FakeDish(is_available=False)
    assert reasons(dish) == ["unavailable"]
    assert reasons(dish, include_unavailable=True) == []


# --- diet: every combination agrees with the Phase 2 rule --------------------


@pytest.mark.parametrize(
    ("diet", "veg_type", "jain"),
    list(itertools.product(Diet, [*VegType, None], [True, False, None])),
)
def test_diet_filter_is_exactly_dish_suits_diet(
    diet: Diet, veg_type: VegType | None, jain: bool | None
) -> None:
    dish = FakeDish(veg_type=veg_type, jain_friendly=jain)
    suits = dish_suits_diet(diet, veg_type, jain)
    assert ("diet" not in reasons(dish, diet=diet)) is suits


@pytest.mark.parametrize(
    ("diet", "allowed"),
    [
        (Diet.VEG, {"veg", "jain"}),
        (Diet.JAIN, {"jain"}),
        (Diet.EGGETARIAN, {"veg", "jain", "egg"}),
        (Diet.NONVEG, {"veg", "jain", "egg", "nonveg", "unknown"}),
    ],
)
def test_the_four_diets(diet: Diet, allowed: set[str]) -> None:
    dishes = {
        "veg": FakeDish(veg_type=VegType.VEG, jain_friendly=False),
        "jain": FakeDish(veg_type=VegType.VEG, jain_friendly=True),
        "egg": FakeDish(veg_type=VegType.EGG),
        "nonveg": FakeDish(veg_type=VegType.NONVEG),
        "unknown": FakeDish(veg_type=None, jain_friendly=None),  # P09
    }
    assert {name for name, d in dishes.items() if not reasons(d, diet=diet)} == allowed


def test_veg_type_is_an_exact_classification() -> None:
    assert reasons(FakeDish(veg_type=VegType.EGG), veg_types=frozenset({VegType.NONVEG})) == [
        "veg_type"
    ]
    assert reasons(FakeDish(veg_type=None), veg_types=frozenset({VegType.VEG})) == ["veg_type"]


# --- allergens: never more permissive than dish_is_allergen_safe -------------


@pytest.mark.parametrize(
    ("dish_allergens", "excluded", "unverifiable"),
    list(
        itertools.product(
            [None, set(), {A.PEANUT}, {A.DAIRY, A.GLUTEN}],
            [frozenset(), frozenset({A.PEANUT}), frozenset({A.DAIRY, A.SOY})],
            [frozenset(), frozenset({"fish"})],
        )
    ),
)
def test_allergen_filter_is_exactly_the_safety_rule(
    dish_allergens: set[Allergen] | None,
    excluded: frozenset[Allergen],
    unverifiable: frozenset[str],
) -> None:
    dish = FakeDish(allergen_set=dish_allergens)
    person = normalize_allergens([*excluded, *unverifiable])
    safe = dish_is_allergen_safe(
        frozenset(dish_allergens) if dish_allergens is not None else None, person
    )
    got = reasons(dish, excluded_allergens=excluded, unverifiable_allergens=unverifiable)
    assert (got == []) is safe


def test_allergen_reasons_name_the_allergen() -> None:
    dish = FakeDish(allergen_set={A.PEANUT, A.DAIRY, A.GLUTEN})
    got = reasons(dish, excluded_allergens=frozenset({A.PEANUT, A.DAIRY, A.SOY}))
    assert got == ["allergen:dairy", "allergen:peanut"]


def test_unknown_allergens_are_never_safe_for_someone_with_allergies() -> None:
    dish = FakeDish(allergen_set=None)  # P08
    assert reasons(dish) == []  # no allergies: fine
    assert reasons(dish, excluded_allergens=frozenset({A.EGG})) == ["allergens_unknown"]


def test_untracked_allergy_means_nothing_is_confirmed_safe() -> None:
    dish = FakeDish(allergen_set=set())  # declares NO allergens
    assert reasons(dish, unverifiable_allergens=frozenset({"fish", "sesame"})) == [
        "allergen_unverifiable:fish",
        "allergen_unverifiable:sesame",
    ]


# --- price, spice, rating, ETA ----------------------------------------------


def test_price_is_inclusive() -> None:
    assert reasons(FakeDish(price_paise=30000), max_price_paise=30000) == []
    assert reasons(FakeDish(price_paise=30001), max_price_paise=30000) == ["price"]


def test_spice_range_is_inclusive() -> None:
    dish = FakeDish(spice_level=3)
    assert reasons(dish, min_spice=3, max_spice=3) == []
    assert reasons(dish, min_spice=4) == ["spice_too_low"]
    assert reasons(dish, max_spice=2) == ["spice_too_high"]


def test_dish_rating() -> None:
    assert reasons(FakeDish(rating=4.2), min_dish_rating=4.2) == []
    assert reasons(FakeDish(rating=4.19), min_dish_rating=4.2) == ["dish_rating"]


def test_eta_is_inclusive_and_unknown_eta_fails_closed() -> None:
    assert reasons(FakeDish(), eta=40, max_eta_minutes=40) == []
    assert reasons(FakeDish(), eta=41, max_eta_minutes=40) == ["eta"]
    assert reasons(FakeDish(), eta=None, max_eta_minutes=40) == ["eta_unknown"]
    assert reasons(FakeDish(), eta=None) == []  # no ETA filter: unknown ETA is fine


def test_every_failing_rule_is_reported_for_the_same_dish() -> None:
    dish = FakeDish(
        veg_type=VegType.NONVEG, price_paise=50000, spice_level=5, rating=3.0,
        allergen_set={A.PEANUT}, is_available=False,
    )  # fmt: skip
    got = reasons(
        dish, eta=90, diet=Diet.VEG, excluded_allergens=frozenset({A.PEANUT}),
        max_price_paise=30000, max_spice=3, min_dish_rating=4.0, max_eta_minutes=45,
        name_tokens=("dosa",),
    )  # fmt: skip
    assert got == [
        "unavailable", "diet", "allergen:peanut", "price", "spice_too_high",
        "dish_rating", "eta", "name",
    ]  # fmt: skip


# --- name search --------------------------------------------------------------


@pytest.mark.parametrize(
    ("query", "tokens"),
    [
        (None, ()),
        ("", ()),
        ("Chinese food for me", ("chinese",)),
        ("  PANEER  biryani, paneer! ", ("paneer", "biryani")),
        ("something for me", ()),
        ("'; DROP TABLE dishes; --", ("drop", "table")),  # "dishes" is a stopword
    ],
)
def test_search_tokens(query: str | None, tokens: tuple[str, ...]) -> None:
    assert search_tokens(query) == tokens


def test_search_tokens_are_capped() -> None:
    assert len(search_tokens(" ".join(f"word{i}" for i in range(20)))) == 8


@pytest.mark.parametrize(
    ("query", "text", "expected"),
    [
        ("biryani", "Veg Dum Biryani (Half)", True),
        ("biryanis", "Paneer Biryani", True),  # plural
        ("chick", "Chicken 65", True),  # prefix
        ("veg biryani", "Veg Dum Biryani", True),  # every word, any order
        ("paneer biryani", "Veg Biryani", False),  # "paneer" missing
        ("ken", "Chicken", False),  # word prefix only, not substring
        ("dosa", "Dosa Junction 7 Desserts Gulab Jamun", True),  # restaurant name text
    ],
)
def test_text_matches(query: str, text: str, expected: bool) -> None:
    assert text_matches(search_tokens(query), text) is expected


def test_name_search_uses_the_searchable_text_when_given() -> None:
    dish = FakeDish(name="Gulab Jamun")
    assert reasons(dish, name_tokens=("biryani",)) == ["name"]
    assert reasons(dish, name_tokens=("biryani",), text="Gulab Jamun Night Owl Biryani") == []

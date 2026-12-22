"""Diet and allergen vocabulary, synonyms and the safety rules."""

import pytest

from app.domain.dietary import (
    ALLERGEN_SYNONYMS,
    DIET_SYNONYMS,
    UNSUPPORTED_ALLERGEN_SYNONYMS,
    Allergen,
    Diet,
    NormalizedAllergens,
    UnsupportedDietError,
    VegType,
    dish_is_allergen_safe,
    dish_suits_diet,
    normalize_allergens,
    normalize_diet,
    suitable_diets,
)

# --- allergen synonyms -------------------------------------------------------


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("peanuts", {Allergen.PEANUT}),  # the eval-token example uses the plural
        ("Peanut", {Allergen.PEANUT}),
        ("  GROUNDNUTS ", {Allergen.PEANUT}),
        ("milk", {Allergen.DAIRY}),
        ("lactose  intolerant", {Allergen.DAIRY}),
        ("prawns", {Allergen.SHELLFISH}),
        ("soya", {Allergen.SOY}),
        ("wheat", {Allergen.GLUTEN}),
        ("eggs", {Allergen.EGG}),
        ("tree nuts", {Allergen.TREE_NUT}),
        ("tree_nut", {Allergen.TREE_NUT}),
        ("cashew", {Allergen.TREE_NUT}),
    ],
)
def test_allergen_synonyms_map_to_canonical_values(word: str, expected: set[Allergen]) -> None:
    result = normalize_allergens([word])
    assert result.canonical == expected
    assert result.can_be_fully_checked


def test_every_canonical_allergen_maps_to_itself() -> None:
    for allergen in Allergen:
        assert normalize_allergens([allergen.value]).canonical == {allergen}


def test_synonym_tables_only_use_known_values() -> None:
    for word, allergens in ALLERGEN_SYNONYMS.items():
        assert word == word.lower().strip(), word
        assert allergens and all(isinstance(a, Allergen) for a in allergens)
    for word in DIET_SYNONYMS:
        assert word == word.lower().strip(), word


def test_ambiguous_nuts_blocks_both_peanut_and_tree_nut() -> None:
    assert normalize_allergens(["nuts"]).canonical == {Allergen.PEANUT, Allergen.TREE_NUT}


def test_unsupported_allergen_is_recognised_but_flagged() -> None:
    result = normalize_allergens(["fish", "sesame"])
    assert result.canonical == frozenset()
    assert result.unsupported == {"fish", "sesame"}
    assert not result.can_be_fully_checked


def test_seafood_means_shellfish_and_untracked_fish() -> None:
    result = normalize_allergens(["seafood"])
    assert result.canonical == {Allergen.SHELLFISH}
    assert result.unsupported == {"fish"}


def test_unknown_allergen_word_is_kept_as_unrecognised_not_dropped() -> None:
    result = normalize_allergens(["penauts", "peanut"])  # typo must not vanish
    assert result.canonical == {Allergen.PEANUT}
    assert result.unrecognized == ("penauts",)
    assert not result.can_be_fully_checked


def test_empty_allergen_words_are_ignored() -> None:
    assert normalize_allergens(["", "   "]) == NormalizedAllergens()


def test_unsupported_table_never_overlaps_canonical_values() -> None:
    assert not set(UNSUPPORTED_ALLERGEN_SYNONYMS) & {a.value for a in Allergen}


# --- diets -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("veg", Diet.VEG),
        ("Vegetarian", Diet.VEG),
        ("jain", Diet.JAIN),
        ("eggetarian", Diet.EGGETARIAN),
        ("nonveg", Diet.NONVEG),
        ("Non-Veg", Diet.NONVEG),
        ("non vegetarian", Diet.NONVEG),
    ],
)
def test_diet_synonyms(word: str, expected: Diet) -> None:
    assert normalize_diet(word) is expected


def test_the_four_required_diets_are_accepted() -> None:
    assert {normalize_diet(d) for d in ("veg", "jain", "eggetarian", "nonveg")} == set(Diet)


def test_vegan_is_explicitly_unsupported() -> None:
    with pytest.raises(UnsupportedDietError):
        normalize_diet("vegan")


@pytest.mark.parametrize("word", ["", "keto", "pescatarian", "veg; drop table users"])
def test_unknown_diet_is_rejected(word: str) -> None:
    with pytest.raises(ValueError, match="diet"):
        normalize_diet(word)


# --- which diets a dish suits -------------------------------------------------


@pytest.mark.parametrize(
    ("veg_type", "jain", "expected"),
    [
        (VegType.VEG, True, {Diet.JAIN, Diet.VEG, Diet.EGGETARIAN, Diet.NONVEG}),
        (VegType.VEG, False, {Diet.VEG, Diet.EGGETARIAN, Diet.NONVEG}),
        (VegType.VEG, None, {Diet.VEG, Diet.EGGETARIAN, Diet.NONVEG}),
        (VegType.EGG, False, {Diet.EGGETARIAN, Diet.NONVEG}),
        (VegType.NONVEG, False, {Diet.NONVEG}),
        # Contradictory source data must NOT make a meat dish jain or veg.
        (VegType.NONVEG, True, {Diet.NONVEG}),
        (VegType.EGG, True, {Diet.EGGETARIAN, Diet.NONVEG}),
        # Unknown veg_type: only people who eat everything.
        (None, True, {Diet.NONVEG}),
    ],
)
def test_suitable_diets(veg_type: VegType | None, jain: bool | None, expected: set[Diet]) -> None:
    assert suitable_diets(veg_type, jain) == expected


def test_jain_diet_requires_jain_friendly_flag() -> None:
    assert dish_suits_diet(Diet.JAIN, VegType.VEG, True)
    assert not dish_suits_diet(Diet.JAIN, VegType.VEG, False)
    assert not dish_suits_diet(Diet.JAIN, VegType.VEG, None)


# --- allergen safety ----------------------------------------------------------


def _person(*words: str) -> NormalizedAllergens:
    return normalize_allergens(list(words))


def test_dish_with_matching_allergen_is_unsafe() -> None:
    assert not dish_is_allergen_safe(frozenset({Allergen.PEANUT}), _person("peanuts"))


def test_dish_without_matching_allergen_is_safe() -> None:
    assert dish_is_allergen_safe(frozenset({Allergen.DAIRY}), _person("peanut"))


def test_unknown_dish_allergens_are_never_safe_for_allergic_people() -> None:
    assert not dish_is_allergen_safe(None, _person("peanut"))


def test_unknown_dish_allergens_are_fine_for_people_without_allergies() -> None:
    assert dish_is_allergen_safe(None, _person())


def test_untracked_allergy_is_never_confirmed_safe() -> None:
    # A "Fish Fry" declares no allergens because the dataset has no fish
    # allergen. That must not be read as "safe for a fish allergy".
    assert not dish_is_allergen_safe(frozenset(), _person("fish"))


def test_unrecognised_allergy_word_is_never_confirmed_safe() -> None:
    assert not dish_is_allergen_safe(frozenset(), _person("penauts"))

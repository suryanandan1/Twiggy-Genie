"""Diets and allergens: the vocabulary, the explicit synonym tables, and the
safety rules that decide whether a dish suits a person.

Design rules (food safety, project rule M5):

1. **Explicit tables only.** Every accepted spelling is listed below. There is
   no fuzzy matching, because a wrong guess could hide an allergy.
2. **Fail closed.** An allergen we do not recognise, or one the dataset does
   not track (for example fish), is never silently ignored.
3. **Missing data is not "safe".** A dish whose allergen list is unknown
   is treated as unsafe for anyone who has an allergy.
4. **No ingredient guessing.** Dish names are never used to add or remove
   allergens. (The dataset validator may *flag* suspicious names for review,
   but it does not change the data.)
"""

from dataclasses import dataclass, field
from enum import StrEnum


class Diet(StrEnum):
    """What a person eats (user-side)."""

    VEG = "veg"  # vegetarian: no meat, fish or egg
    JAIN = "jain"  # vegetarian + the dish must be marked jain_friendly
    EGGETARIAN = "eggetarian"  # vegetarian + eggs
    NONVEG = "nonveg"  # eats everything


class VegType(StrEnum):
    """What a dish is (dataset field ``veg_type``)."""

    VEG = "veg"
    EGG = "egg"
    NONVEG = "nonveg"


class Allergen(StrEnum):
    """Allergens the official dataset tracks. These seven values are exactly
    those found in dishes.json; the dataset validator checks that this stays
    true."""

    DAIRY = "dairy"
    EGG = "egg"
    GLUTEN = "gluten"
    PEANUT = "peanut"
    SHELLFISH = "shellfish"
    SOY = "soy"
    TREE_NUT = "tree_nut"


# ---------------------------------------------------------------------------
# Synonym tables. Keys are lower-case, single-spaced. Add spellings here (with
# a test) rather than loosening the matching code.
# ---------------------------------------------------------------------------

_A = Allergen
ALLERGEN_SYNONYMS: dict[str, frozenset[Allergen]] = {
    # dairy
    "dairy": frozenset({_A.DAIRY}),
    "milk": frozenset({_A.DAIRY}),
    "lactose": frozenset({_A.DAIRY}),
    "lactose intolerance": frozenset({_A.DAIRY}),
    "lactose intolerant": frozenset({_A.DAIRY}),
    "milk products": frozenset({_A.DAIRY}),
    "cheese": frozenset({_A.DAIRY}),
    "paneer": frozenset({_A.DAIRY}),
    "butter": frozenset({_A.DAIRY}),
    "ghee": frozenset({_A.DAIRY}),
    "curd": frozenset({_A.DAIRY}),
    "yogurt": frozenset({_A.DAIRY}),
    "yoghurt": frozenset({_A.DAIRY}),
    "cream": frozenset({_A.DAIRY}),
    # egg
    "egg": frozenset({_A.EGG}),
    "eggs": frozenset({_A.EGG}),
    # gluten
    "gluten": frozenset({_A.GLUTEN}),
    "wheat": frozenset({_A.GLUTEN}),
    "maida": frozenset({_A.GLUTEN}),
    "atta": frozenset({_A.GLUTEN}),
    "barley": frozenset({_A.GLUTEN}),
    "rye": frozenset({_A.GLUTEN}),
    "celiac": frozenset({_A.GLUTEN}),
    "coeliac": frozenset({_A.GLUTEN}),
    # peanut
    "peanut": frozenset({_A.PEANUT}),
    "peanuts": frozenset({_A.PEANUT}),
    "groundnut": frozenset({_A.PEANUT}),
    "groundnuts": frozenset({_A.PEANUT}),
    "peanut butter": frozenset({_A.PEANUT}),
    # shellfish (the dataset tags prawn and crab dishes with it)
    "shellfish": frozenset({_A.SHELLFISH}),
    "prawn": frozenset({_A.SHELLFISH}),
    "prawns": frozenset({_A.SHELLFISH}),
    "shrimp": frozenset({_A.SHELLFISH}),
    "shrimps": frozenset({_A.SHELLFISH}),
    "crab": frozenset({_A.SHELLFISH}),
    "crabs": frozenset({_A.SHELLFISH}),
    "lobster": frozenset({_A.SHELLFISH}),
    "crustacean": frozenset({_A.SHELLFISH}),
    "crustaceans": frozenset({_A.SHELLFISH}),
    # "seafood" covers shellfish (tracked) AND fish (not tracked): it is also
    # listed in UNSUPPORTED_ALLERGEN_SYNONYMS below.
    "seafood": frozenset({_A.SHELLFISH}),
    # soy
    "soy": frozenset({_A.SOY}),
    "soya": frozenset({_A.SOY}),
    "soybean": frozenset({_A.SOY}),
    "soybeans": frozenset({_A.SOY}),
    "soy sauce": frozenset({_A.SOY}),
    # tree nuts
    "tree_nut": frozenset({_A.TREE_NUT}),
    "tree nut": frozenset({_A.TREE_NUT}),
    "tree nuts": frozenset({_A.TREE_NUT}),
    "tree_nuts": frozenset({_A.TREE_NUT}),
    "almond": frozenset({_A.TREE_NUT}),
    "almonds": frozenset({_A.TREE_NUT}),
    "badam": frozenset({_A.TREE_NUT}),
    "cashew": frozenset({_A.TREE_NUT}),
    "cashews": frozenset({_A.TREE_NUT}),
    "kaju": frozenset({_A.TREE_NUT}),
    "walnut": frozenset({_A.TREE_NUT}),
    "walnuts": frozenset({_A.TREE_NUT}),
    "pistachio": frozenset({_A.TREE_NUT}),
    "pistachios": frozenset({_A.TREE_NUT}),
    "hazelnut": frozenset({_A.TREE_NUT}),
    "hazelnuts": frozenset({_A.TREE_NUT}),
    # "nuts" is ambiguous in everyday speech (people often mean peanuts too),
    # so it maps to BOTH. Blocking more is the safe direction.
    "nut": frozenset({_A.PEANUT, _A.TREE_NUT}),
    "nuts": frozenset({_A.PEANUT, _A.TREE_NUT}),
}

# Real allergens that the dataset does NOT track. We recognise them so we can
# tell the user honestly that we cannot check them, instead of pretending a
# dish is safe. Example: "Fish Fry" declares no allergens because the dataset
# has no "fish" allergen at all.
UNSUPPORTED_ALLERGEN_SYNONYMS: dict[str, str] = {
    "fish": "fish",
    "seafood": "fish",
    "sesame": "sesame",
    "til": "sesame",
    "mustard": "mustard",
    "celery": "celery",
    "lupin": "lupin",
    "mollusc": "mollusc",
    "molluscs": "mollusc",
    "mollusk": "mollusc",
    "mollusks": "mollusc",
    "squid": "mollusc",
    "oyster": "mollusc",
    "oysters": "mollusc",
    "sulphite": "sulphite",
    "sulphites": "sulphite",
    "sulfite": "sulphite",
    "sulfites": "sulphite",
    "corn": "corn",
    "garlic": "garlic",
    "onion": "onion",
}

DIET_SYNONYMS: dict[str, Diet] = {
    "veg": Diet.VEG,
    "vegetarian": Diet.VEG,
    "pure veg": Diet.VEG,
    "pure vegetarian": Diet.VEG,
    "jain": Diet.JAIN,
    "eggetarian": Diet.EGGETARIAN,
    "egg": Diet.EGGETARIAN,
    "ovo vegetarian": Diet.EGGETARIAN,
    "ovo-vegetarian": Diet.EGGETARIAN,
    "nonveg": Diet.NONVEG,
    "non-veg": Diet.NONVEG,
    "non veg": Diet.NONVEG,
    "non vegetarian": Diet.NONVEG,
    "non-vegetarian": Diet.NONVEG,
}

# Diets the dataset cannot support: there is no vegan flag, and "no dairy"
# alone does not make a dish vegan (it may contain egg or honey).
UNSUPPORTED_DIETS = frozenset({"vegan"})


def _clean(term: str) -> str:
    return " ".join(term.strip().lower().split())


class UnsupportedDietError(ValueError):
    pass


def normalize_diet(value: str) -> Diet:
    """Map a diet word to a Diet. Raises ValueError if it is not recognised."""
    key = _clean(value)
    if key in UNSUPPORTED_DIETS:
        raise UnsupportedDietError(
            f"diet {value!r} is not supported: the dataset has no information to check it"
        )
    try:
        return DIET_SYNONYMS[key]
    except KeyError:
        raise ValueError(f"unknown diet {value!r}") from None


@dataclass(frozen=True)
class NormalizedAllergens:
    """The result of reading a list of allergy words."""

    canonical: frozenset[Allergen] = frozenset()
    # Recognised allergens that the dataset does not track (e.g. "fish").
    unsupported: frozenset[str] = frozenset()
    # Words we do not recognise at all. Callers should reject these rather
    # than guess (a typo like "penauts" must not be silently dropped).
    unrecognized: tuple[str, ...] = field(default_factory=tuple)

    @property
    def can_be_fully_checked(self) -> bool:
        return not self.unsupported and not self.unrecognized


def normalize_allergens(terms: list[str] | tuple[str, ...]) -> NormalizedAllergens:
    canonical: set[Allergen] = set()
    unsupported: set[str] = set()
    unrecognized: list[str] = []
    for term in terms:
        key = _clean(term)
        if not key:
            continue
        known = False
        if key in ALLERGEN_SYNONYMS:  # a word may be in both tables
            canonical |= ALLERGEN_SYNONYMS[key]
            known = True
        if key in UNSUPPORTED_ALLERGEN_SYNONYMS:
            unsupported.add(UNSUPPORTED_ALLERGEN_SYNONYMS[key])
            known = True
        if not known and term not in unrecognized:
            unrecognized.append(term)
    return NormalizedAllergens(
        canonical=frozenset(canonical),
        unsupported=frozenset(unsupported),
        unrecognized=tuple(unrecognized),
    )


# ---------------------------------------------------------------------------
# Safety rules
# ---------------------------------------------------------------------------


def suitable_diets(veg_type: VegType | None, jain_friendly: bool | None) -> frozenset[Diet]:
    """Which diets may eat a dish, using ONLY the dataset's own fields.

    - jain:       veg_type is veg AND jain_friendly is True
    - veg:        veg_type is veg
    - eggetarian: veg_type is veg or egg
    - nonveg:     always
    Unknown veg_type: only nonveg, because we cannot vouch for anything else.
    A dish marked jain_friendly but not veg is contradictory; it is NOT
    treated as jain (the validator reports it as an error).
    """
    diets = {Diet.NONVEG}
    if veg_type in (VegType.VEG, VegType.EGG):
        diets.add(Diet.EGGETARIAN)
    if veg_type is VegType.VEG:
        diets.add(Diet.VEG)
        if jain_friendly is True:
            diets.add(Diet.JAIN)
    return frozenset(diets)


def dish_suits_diet(diet: Diet, veg_type: VegType | None, jain_friendly: bool | None) -> bool:
    return diet in suitable_diets(veg_type, jain_friendly)


def dish_is_allergen_safe(
    dish_allergens: frozenset[Allergen] | None, person: NormalizedAllergens
) -> bool:
    """True only when we can positively confirm the dish is safe for the person.

    - No allergies at all: safe.
    - The person has an allergen we cannot check (unsupported/unrecognised):
      NOT safe, because the dataset cannot prove anything about it.
    - The dish's allergen list is unknown (None): NOT safe.
    - Otherwise: safe if the two sets do not overlap.
    """
    if not person.canonical and person.can_be_fully_checked:
        return True
    if not person.can_be_fully_checked:
        return False
    if dish_allergens is None:
        return False
    return not (dish_allergens & person.canonical)

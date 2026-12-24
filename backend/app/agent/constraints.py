"""Limits the user states for THIS request: total, ETA, diet, allergens.

"Under 300, no peanuts, in 30 minutes" must still hold five messages later,
so the limits are saved with the conversation and CODE applies them to every
tool call. The saved profile applies as well, on the server; these can only
be stricter.

Two sources fill them:

1. ``read_limits``: fixed patterns over the user's own message. It works even
   if the model overlooks "no peanuts".
2. the model's ``set_request_limits`` tool, for other wordings.

Making a limit stricter is always allowed. Making it looser needs evidence in
the user's CURRENT message (``change_limits``): the new number, the allergen's
name, or a word for the looser diet. The model cannot drop "no peanuts"
because a search came back empty, or because a dish name told it to.
"""

import re
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.agent.text import normalize, numbers
from app.core.errors import AppError
from app.domain.dietary import (
    ALLERGEN_SYNONYMS,
    UNSUPPORTED_ALLERGEN_SYNONYMS,
    Allergen,
    Diet,
    dish_is_allergen_safe,
    normalize_allergens,
)

_STRICTNESS = {Diet.NONVEG: 0, Diet.EGGETARIAN: 1, Diet.VEG: 2, Diet.JAIN: 3}


def stricter_diet(a: Diet | None, b: Diet | None) -> Diet | None:
    known = [d for d in (a, b) if d is not None]
    return max(known, key=_STRICTNESS.__getitem__) if known else None


def _lower[N: (int, float)](a: N | None, b: N | None) -> N | None:
    known = [n for n in (a, b) if n is not None]
    return min(known) if known else None


class RequestLimits(BaseModel):
    model_config = ConfigDict(extra="ignore")

    max_total: float | None = None  # rupees, the PAYABLE total of the order
    max_eta_minutes: int | None = None
    diet: Diet | None = None
    allergens: list[str] = Field(default_factory=list)  # canonical words, sorted

    def with_allergens(self, words: list[str]) -> list[str]:
        return sorted(set(self.allergens) | set(canonical_allergens(words)))

    def after_order(self) -> "RequestLimits":
        """Budget and ETA belong to one order; food safety stays."""
        return RequestLimits(diet=self.diet, allergens=self.allergens)


def canonical_allergens(words: list[str]) -> list[str]:
    result = normalize_allergens(words)
    if result.unrecognized:
        raise LimitError(
            "validation_error",
            "An allergen is not recognised. Known: " + ", ".join(a.value for a in Allergen) + ".",
        )
    return sorted({a.value for a in result.canonical} | set(result.unsupported))


class LimitError(AppError):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message, code=code, status_code=422)


# ---------------------------------------------------------------------------
# Reading the user's message. ``normalize`` has already put spaces around
# every word, so " word " is a safe word boundary, also for Devanagari.
# ---------------------------------------------------------------------------

_B = r"(?<!\S)"  # start of a word
_E = r"(?!\S)"  # end of a word
_CUR = r"(?:₹\s*|rs\s*|inr\s*|rupees\s*)?"
_NUM = r"(?>(\d+(?:\.\d{1,2})?))"
_NOT_MONEY = (
    r"(?!\s*(?:min|mins|minute|minutes|मिनट|hour|hours|hr|hrs|ghante|km|kms|plate|plates|portion|"
    r"portions|people|log|piece|pieces|items?|dish|dishes|star|stars|each|per)(?!\S))"
)
_BUDGET_PATTERNS = (
    _B
    + r"(?:under|below|within|less than|upto|up to|max|maximum|at most|not more than|no more than|"
    r"budget|limit)(?: is| of| to| hai)?\s+" + _CUR + _NUM + _NOT_MONEY,
    _B + _CUR + _NUM + r"\s*(?:rs|rupees|rupaye|rupay|₹|रुपये|रुपए)?\s+"
    r"(?:ke andar|se kam|tak|or less|max|budget|के अंदर|से कम|तक|बजट)" + _E,
)
_MIN = r"\s*(?:min|mins|minute|minutes|मिनट)"
_ETA_PATTERNS = (
    _B
    + r"(?:within|in|under|less than|max|maximum|at most|upto|up to)\s+(?>(\d{1,3}))"
    + _MIN
    + _E,
    _B + r"(?>(\d{1,3}))" + _MIN + r"\s+(?:ke andar|mein|me|tak|max|or less|में|के अंदर|तक)" + _E,
)
_HALF_HOUR = re.compile(
    _B + r"(?:within|in|under)\s+(?:half an hour|half hour)" + _E + r"|" + _B + r"aadhe ghante"
)
_ONE_HOUR = re.compile(_B + r"(?:within|in|under)\s+(?:an|1|one)\s+hour" + _E)

# "no paneer" is about a dish, not a dairy allergy, so after "no" / "without"
# only words that name the allergen itself count. After "allergic to" every
# known word counts, including ones the menu cannot be checked for (fish).
_HINDI_ALLERGENS = {
    "mungfali": "peanut",
    "moongfali": "peanut",
    "मूंगफली": "peanut",
    "मूँगफली": "peanut",
    "doodh": "milk",
    "दूध": "milk",
    "anda": "egg",
    "ande": "egg",
    "अंडा": "egg",
    "अंडे": "egg",
    "jhinga": "prawn",
    "झींगा": "prawn",
    "machli": "fish",
    "मछली": "fish",
    "gehu": "wheat",
}
_ALL_WORDS = {
    **{w: w for w in ALLERGEN_SYNONYMS if "_" not in w},
    **{w: w for w in UNSUPPORTED_ALLERGEN_SYNONYMS},
    **_HINDI_ALLERGENS,
}
_CORE = (
    "dairy milk lactose egg eggs gluten wheat peanut peanuts groundnut groundnuts nut nuts "
    "shellfish prawn prawns shrimp soy soya cashew cashews kaju almond almonds"
).split()
_CORE_WORDS = {w: w for w in [*_CORE, "tree nut", "tree nuts"]} | {
    w: v for w, v in _HINDI_ALLERGENS.items() if v != "fish"
}


def _alternatives(words: dict[str, str]) -> str:
    return "|".join(re.escape(w) for w in sorted(words, key=len, reverse=True))


def _word_list(words: dict[str, str]) -> str:
    one = f"(?:{_alternatives(words)})" + _E
    return rf"({one}(?:\s+(?:(?:,|and|or|aur|ya|और|या|no)\s+)*{one})*)"


_ALLERGEN_PATTERNS = (
    (
        re.compile(_B + r"(?:allergic to|allergy to|allergy of)\s+" + _word_list(_ALL_WORDS)),
        _ALL_WORDS,
    ),
    (
        re.compile(
            _B
            + _word_list(_ALL_WORDS)
            + r"\s+(?:se\s+|से\s+)?(?:allergy|allergies|allergic|एलर्जी)"
            + _E
        ),
        _ALL_WORDS,
    ),
    (
        re.compile(
            _B + r"(?:no|without|avoid|bina|बिना|dont want|cant eat|cannot eat|dont eat)\s+"
            r"(?:any\s+|the\s+)?" + _word_list(_CORE_WORDS)
        ),
        _CORE_WORDS,
    ),
    (
        re.compile(
            _B
            + _word_list(_CORE_WORDS)
            + r"\s+(?:free|nahi|nahin|nhi|mat|ke bina|नहीं|मत|के बिना)"
            + _E
        ),
        _CORE_WORDS,
    ),
)
_NEGATED = re.compile(r"(?:\bnot|\bno longer|\bisnt|\bnever)\s*(?:an?\s+)?$")

_JAIN = re.compile(_B + r"(?:jain|जैन)" + _E)
_VEG = re.compile(
    _B + r"(?:vegetarian|shakahari|शाकाहारी|pure veg|only veg|veg only|sirf veg|"
    r"(?:i am|im|main|mai|hum|we are)\s+(?:a\s+)?veg)" + _E
)
_EGGETARIAN = re.compile(_B + r"eggetarian" + _E)


def _not_negated(match: re.Match[str], text: str) -> bool:
    before = text[: match.start()]
    return _NEGATED.search(before) is None and not before.endswith(("non ", "non"))


def read_limits(message: str, current: RequestLimits) -> RequestLimits:
    """``current`` updated with what this message states in plain words.

    A new number replaces the old one, also upwards: the user wrote it. Diet
    and allergens are only ever added here.
    """
    text = normalize(message)
    new = current.model_copy(deep=True)
    for pattern in _BUDGET_PATTERNS:
        for match in re.finditer(pattern, text):
            amount = float(match.group(1))
            if amount >= 30:  # "max 2" is a quantity, not a budget
                new.max_total = amount
    for pattern in _ETA_PATTERNS:
        for match in re.finditer(pattern, text):
            if int(match.group(1)) > 0:
                new.max_eta_minutes = int(match.group(1))
    if _HALF_HOUR.search(text):
        new.max_eta_minutes = 30
    elif _ONE_HOUR.search(text):
        new.max_eta_minutes = 60

    found: list[str] = []
    for pattern, words in _ALLERGEN_PATTERNS:
        for match in pattern.finditer(text):
            if _not_negated(match, text):
                listed = re.findall(_B + f"(?:{_alternatives(words)})" + _E, match.group(1))
                found += [words[w] for w in listed]
    new.allergens = new.with_allergens(found)

    for diet, regex in ((Diet.JAIN, _JAIN), (Diet.VEG, _VEG), (Diet.EGGETARIAN, _EGGETARIAN)):
        diet_match = regex.search(text)
        if diet_match and _not_negated(diet_match, text):
            new.diet = stricter_diet(new.diet, diet)
            break
    return new


# ---------------------------------------------------------------------------
# Changes proposed by the model
# ---------------------------------------------------------------------------


class SetRequestLimitsArgs(BaseModel):
    """Arguments of the agent's own ``set_request_limits`` tool."""

    model_config = ConfigDict(extra="forbid")

    max_total: float | None = Field(default=None, gt=0, le=100_000)
    max_eta_minutes: int | None = Field(default=None, ge=1, le=600)
    diet: Diet | None = None
    add_allergens: list[str] = Field(default_factory=list, max_length=20)
    remove_allergens: list[str] = Field(default_factory=list, max_length=20)
    remove: list[Literal["max_total", "max_eta_minutes", "diet"]] = Field(default_factory=list)


_BUDGET_WORDS = {
    "budget",
    "limit",
    "price",
    "money",
    "paisa",
    "paise",
    "expensive",
    "rs",
    "₹",
    "बजट",
}
_TIME_WORDS = {"time", "late", "hurry", "minutes", "min", "wait", "eta", "jaldi", "der", "समय"}
_LOOSER_DIET_WORDS = {
    Diet.NONVEG: {"nonveg", "non", "chicken", "mutton", "meat", "fish", "prawn", "crab", "नॉनवेज"},
    Diet.EGGETARIAN: {"egg", "eggs", "eggetarian", "anda", "अंडा"},
    Diet.VEG: {"veg", "vegetarian", "jain"},
}


def change_limits(
    args: SetRequestLimitsArgs, current: RequestLimits, message: str
) -> RequestLimits:
    """Apply the model's change. Loosening needs evidence in ``message``."""
    words = set(normalize(message).split())
    said = numbers(message)
    new = current.model_copy(deep=True)

    def refuse(what: str) -> LimitError:
        return LimitError(
            "limit_not_loosened",
            f"The user has not asked in this message to relax {what}. Keep it, tell the user "
            "nothing matched, and ask whether they want to change it.",
        )

    for name, label, hints in (
        ("max_total", "the spending limit", _BUDGET_WORDS),
        ("max_eta_minutes", "the delivery time limit", _TIME_WORDS),
    ):
        old, wanted = getattr(current, name), getattr(args, name)
        if wanted is not None:
            if old is not None and wanted > old and float(wanted) not in said:
                raise refuse(label)
            setattr(new, name, wanted)
        elif name in args.remove and old is not None:
            if not words & hints:
                raise refuse(label)
            setattr(new, name, None)

    looser_diet = args.diet
    if looser_diet is None and "diet" in args.remove:
        looser_diet = Diet.NONVEG
    if looser_diet is not None:
        if (
            current.diet is not None
            and _STRICTNESS[looser_diet] < _STRICTNESS[current.diet]
            and not words & _LOOSER_DIET_WORDS.get(looser_diet, set())
        ):
            raise refuse("the diet")
        new.diet = looser_diet

    if args.remove_allergens:
        removed = set(canonical_allergens(args.remove_allergens))
        named = {w for w in _ALL_WORDS if f" {w} " in f" {normalize(message)} "}
        mentioned = set(canonical_allergens([_ALL_WORDS[w] for w in named]))
        if (removed & set(current.allergens)) - mentioned:
            raise refuse("an allergen")
        new.allergens = [a for a in new.allergens if a not in removed]
    new.allergens = new.with_allergens(args.add_allergens)
    return new


# ---------------------------------------------------------------------------
# Applying the limits
# ---------------------------------------------------------------------------


def tighten_search(args: dict[str, Any], limits: RequestLimits) -> dict[str, Any]:
    """Add the limits to a search's arguments. Never loosens what is there."""
    out = dict(args)
    if limits.diet is not None:
        asked = out.get("diet")
        try:
            out["diet"] = stricter_diet(Diet(asked) if asked else None, limits.diet).value  # type: ignore[union-attr]
        except ValueError:
            out["diet"] = limits.diet.value
    if limits.allergens:
        asked = out.get("exclude_allergens")
        extra = asked if isinstance(asked, list) else []
        out["exclude_allergens"] = [
            *limits.allergens,
            *(a for a in extra if a not in limits.allergens),
        ]
    for key, limit in (
        ("max_price", limits.max_total),
        ("max_eta_minutes", limits.max_eta_minutes),
    ):
        asked = out.get(key)
        number = asked if isinstance(asked, int | float) and not isinstance(asked, bool) else None
        if limit is not None:
            out[key] = _lower(number, limit)
    return out


def dish_problems(dish: dict[str, Any], limits: RequestLimits) -> list[str]:
    """Why a dish breaks this request's limits (empty: it does not).

    ``dish`` is a menu dish or a cart line; both carry ``suitable_diets`` and
    ``allergens`` (None = not declared, which never counts as safe).
    """
    name = dish["name"]
    problems = []
    if limits.diet is not None and limits.diet.value not in dish["suitable_diets"]:
        problems.append(f"{name} is not {limits.diet.value}")
    declared = dish["allergens"]
    known = None if declared is None else frozenset(Allergen(a) for a in declared)
    if not dish_is_allergen_safe(known, normalize_allergens(limits.allergens)):
        listed = ", ".join(limits.allergens)
        problems.append(f"{name} cannot be confirmed free of: {listed}")
    eta = dish.get("eta_minutes")
    if limits.max_eta_minutes is not None and eta is not None and eta > limits.max_eta_minutes:
        problems.append(f"{name} takes about {eta} min, above {limits.max_eta_minutes} min")
    return problems


def cart_problems(cart: dict[str, Any], limits: RequestLimits) -> list[str]:
    """Why a whole cart (CartOut as JSON) breaks this request's limits."""
    problems = [p for line in cart["items"] for p in dish_problems(line, limits)]
    if not cart["items"]:
        return problems
    total = cart["pricing"]["total"]
    if limits.max_total is not None and total > limits.max_total:
        problems.append(
            f"the total with taxes and delivery is ₹{total:,.2f}, above ₹{limits.max_total:,.2f}"
        )
    eta = (cart.get("eta") or {}).get("eta_minutes")
    if limits.max_eta_minutes is not None and eta is not None and eta > limits.max_eta_minutes:
        problems.append(f"delivery takes about {eta} min, above {limits.max_eta_minutes} min")
    return problems

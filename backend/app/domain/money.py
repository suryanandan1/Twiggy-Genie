"""Money is stored and calculated as whole **paise** (1 rupee = 100 paise).

Why integers: binary floating point cannot represent most decimal amounts
exactly (0.1 + 0.2 != 0.3), so totals drift. Integer paise are exact, and
adding, multiplying by a quantity and comparing them is always correct.
Convert to rupees only when showing an amount to a person.
"""

from decimal import Decimal

PAISE_PER_RUPEE = 100

# M5: orders ABOVE this total need an additional explicit confirmation.
HIGH_VALUE_THRESHOLD_RUPEES = 2_000
HIGH_VALUE_THRESHOLD_PAISE = HIGH_VALUE_THRESHOLD_RUPEES * PAISE_PER_RUPEE


def rupees_to_paise(rupees: int) -> int:
    """Convert whole rupees (as in the dataset's ``price``) to paise.

    Only plain integers are accepted: a float such as 199.99 or a bool would
    hide a data problem, so they raise TypeError instead of being rounded.
    """
    if isinstance(rupees, bool) or not isinstance(rupees, int):
        raise TypeError(f"rupees must be an int, got {type(rupees).__name__}")
    return rupees * PAISE_PER_RUPEE


def decimal_rupees_to_paise(rupees: Decimal) -> int:
    """Convert an amount a person typed (e.g. ``Decimal("499.50")``) to paise.

    Exact: a Decimal holds 499.50 exactly, unlike a float. More than two
    decimal places (499.505) cannot be paid in paise, so it raises ValueError
    instead of rounding.
    """
    if not isinstance(rupees, Decimal) or not rupees.is_finite():
        raise TypeError("rupees must be a finite Decimal")
    paise = rupees * PAISE_PER_RUPEE
    if paise != paise.to_integral_value():
        raise ValueError("amounts can have at most 2 decimal places")
    return int(paise)


def paise_to_rupees(paise: int) -> float:
    """For display and JSON only (e.g. 49950 -> 499.5). Never calculate with it."""
    return paise / PAISE_PER_RUPEE


def is_high_value(total_paise: int) -> bool:
    """True when a total is above ₹2,000 (exactly ₹2,000 is not)."""
    return total_paise > HIGH_VALUE_THRESHOLD_PAISE

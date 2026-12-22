"""Money is stored and calculated as whole **paise** (1 rupee = 100 paise).

Why integers: binary floating point cannot represent most decimal amounts
exactly (0.1 + 0.2 != 0.3), so totals drift. Integer paise are exact, and
adding, multiplying by a quantity and comparing them is always correct.
Convert to rupees only when showing an amount to a person.
"""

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


def is_high_value(total_paise: int) -> bool:
    """True when a total is above ₹2,000 (exactly ₹2,000 is not)."""
    return total_paise > HIGH_VALUE_THRESHOLD_PAISE

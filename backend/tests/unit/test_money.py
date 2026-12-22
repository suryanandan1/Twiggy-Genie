"""Money is integer paise; the high-value rule is 'strictly above ₹2,000'."""

from decimal import Decimal

import pytest

from app.domain.money import (
    HIGH_VALUE_THRESHOLD_PAISE,
    PAISE_PER_RUPEE,
    decimal_rupees_to_paise,
    is_high_value,
    paise_to_rupees,
    rupees_to_paise,
)


def test_rupees_to_paise_is_exact() -> None:
    assert rupees_to_paise(0) == 0
    assert rupees_to_paise(92) == 9_200
    assert rupees_to_paise(706) == 70_600
    assert rupees_to_paise(2_000) == HIGH_VALUE_THRESHOLD_PAISE == 200_000
    assert PAISE_PER_RUPEE == 100


@pytest.mark.parametrize("bad", [199.99, 200.0, True, "200", None])
def test_rupees_to_paise_refuses_non_integers(bad: object) -> None:
    with pytest.raises(TypeError):
        rupees_to_paise(bad)  # type: ignore[arg-type]


def test_integer_sums_do_not_drift_like_floats() -> None:
    # The reason money is not a float: 0.1 + 0.2 != 0.3 in binary floating point.
    assert 0.1 + 0.2 != 0.3
    assert 10 + 20 == 30  # the same amounts in paise


@pytest.mark.parametrize(
    ("total_paise", "expected"),
    [
        (199_999, False),
        (200_000, False),  # exactly ₹2,000 is NOT above ₹2,000
        (200_001, True),  # one paisa more is
        (1_000_000, True),
    ],
)
def test_high_value_threshold_is_strictly_above_2000_rupees(
    total_paise: int, expected: bool
) -> None:
    assert is_high_value(total_paise) is expected


@pytest.mark.parametrize(
    ("rupees", "paise"),
    [
        (Decimal(500), 50000),
        (Decimal("499.50"), 49950),
        (Decimal("0.01"), 1),
        (Decimal("1e2"), 10000),
    ],
)
def test_decimal_rupees_to_paise_is_exact(rupees: Decimal, paise: int) -> None:
    assert decimal_rupees_to_paise(rupees) == paise


def test_decimal_rupees_with_fractions_of_a_paisa_are_refused() -> None:
    with pytest.raises(ValueError, match="at most 2 decimal places"):
        decimal_rupees_to_paise(Decimal("499.505"))


@pytest.mark.parametrize("value", [499.5, 500, "500", Decimal("NaN"), Decimal("Infinity")])
def test_decimal_rupees_to_paise_needs_a_finite_decimal(value: object) -> None:
    with pytest.raises(TypeError):
        decimal_rupees_to_paise(value)  # type: ignore[arg-type]


def test_paise_to_rupees_is_for_display() -> None:
    assert paise_to_rupees(49950) == 499.5
    assert paise_to_rupees(1) == 0.01

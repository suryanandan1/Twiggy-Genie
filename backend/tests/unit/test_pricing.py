"""The fee policy (app/domain/pricing.py): integer paise, no floats."""

import math

import pytest

from app.domain.pricing import EMPTY_CART_PRICING, FeePolicy, PriceLine, price_cart

POLICY = FeePolicy()  # 5% GST; Rs 25 for 3 km, then Rs 7 per started km


@pytest.mark.parametrize(
    ("subtotal", "taxes"),
    [
        (0, 0),
        (24_000, 1_200),  # Rs 240 -> Rs 12
        (12_345, 617),  # 617.25 -> 617
        (12_350, 618),  # 617.50 -> 618 (half-up)
        (12_370, 619),  # 618.50 -> 619
        (1, 0),  # 0.05 paise -> 0
        (10, 1),  # 0.5 paise -> 1
        (7_060_000, 353_000),  # 50 x Rs 1,412: exact
    ],
)
def test_taxes_are_five_percent_rounded_half_up(subtotal: int, taxes: int) -> None:
    assert POLICY.taxes_paise(subtotal) == taxes


@pytest.mark.parametrize(
    ("km", "fee"),
    [
        (0.0, 2_500),
        (3.0, 2_500),  # included distance
        (3.001, 3_200),  # a started km is charged
        (4.0, 3_200),
        (5.071, 4_600),  # 2.071 -> 3 km
        (13.663, 10_200),  # 10.663 -> 11 km
        (3.0 + 0.1 + 0.2, 3_200),  # float noise does not add a second km
    ],
)
def test_delivery_fee_by_distance(km: float, fee: int) -> None:
    assert POLICY.delivery_fee_paise(km) == fee


def test_documented_cart_example() -> None:
    # 2 x Masala Dosa (Rs 120) from 5.071 km away.
    pricing = price_cart([PriceLine(12_000, 2)], 5.071, POLICY)
    assert (pricing.subtotal_paise, pricing.taxes_paise, pricing.delivery_fee_paise) == (
        24_000,
        1_200,
        4_600,
    )
    assert pricing.total_paise == 29_800


def test_total_is_the_sum_of_the_parts_for_many_lines() -> None:
    lines = [PriceLine(12_000, 2), PriceLine(25_000, 1), PriceLine(9_200, 7)]
    pricing = price_cart(lines, 9.5, POLICY)
    subtotal = 24_000 + 25_000 + 64_400
    assert pricing.subtotal_paise == subtotal
    assert pricing.total_paise == subtotal + POLICY.taxes_paise(subtotal) + 2_500 + 7 * 700


def test_removing_food_never_raises_the_total() -> None:
    # The fee ignores the subtotal and taxes only grow with it, so the total
    # is monotonic: the cart's "decreases are always allowed" rule needs it.
    for subtotal in range(0, 50_000, 37):
        smaller = POLICY.taxes_paise(subtotal) + subtotal
        bigger = POLICY.taxes_paise(subtotal + 1) + subtotal + 1
        assert bigger >= smaller


def test_empty_cart_costs_nothing() -> None:
    assert price_cart([], None, POLICY) is EMPTY_CART_PRICING
    assert EMPTY_CART_PRICING.total_paise == 0


def test_a_non_empty_cart_needs_a_distance() -> None:
    with pytest.raises(ValueError, match="delivery distance"):
        price_cart([PriceLine(100, 1)], None, POLICY)


@pytest.mark.parametrize("line", [PriceLine(0, 1), PriceLine(100, 0), PriceLine(-5, 1)])
def test_invalid_lines(line: PriceLine) -> None:
    with pytest.raises(ValueError):
        price_cart([line], 1.0, POLICY)


@pytest.mark.parametrize("km", [-1.0, math.nan, math.inf])
def test_invalid_distances(km: float) -> None:
    with pytest.raises(ValueError):
        POLICY.delivery_fee_paise(km)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"tax_rate_basis_points": -1},
        {"tax_rate_basis_points": 10_001},
        {"delivery_base_paise": -1},
        {"delivery_per_km_paise": -1},
        {"delivery_included_km": -0.5},
        {"delivery_included_km": math.nan},
    ],
)
def test_invalid_policies(kwargs: dict) -> None:
    with pytest.raises(ValueError):
        FeePolicy(**kwargs)


def test_negative_subtotal_is_refused() -> None:
    with pytest.raises(ValueError):
        POLICY.taxes_paise(-1)


def test_policy_is_configurable_and_described() -> None:
    policy = FeePolicy(
        tax_rate_basis_points=1_800, delivery_base_paise=0, delivery_included_km=0,
        delivery_per_km_paise=1_000,
    )  # fmt: skip
    assert policy.taxes_paise(10_000) == 1_800
    assert policy.delivery_fee_paise(2.5) == 3_000
    tax, delivery = POLICY.describe()
    assert tax == "5% GST on the food subtotal, rounded to the nearest paisa"
    assert delivery == "₹25 for the first 3 km, then ₹7 for every started km"

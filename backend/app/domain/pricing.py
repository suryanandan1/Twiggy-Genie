"""What a cart costs: subtotal, taxes, delivery fee and total (D-044).

The official dataset has dish prices but no taxes or fees, so we use a
small, documented, configurable policy. Every amount is integer paise
(app/domain/money.py); there are no floats anywhere in this module.

    subtotal     = sum of (dish price x quantity)          actual dataset prices
    taxes        = 5% GST on the subtotal, rounded half-up to the paisa
    delivery fee = Rs 25 for the first 3 km
                   + Rs 7 for every started km after that
    total        = subtotal + taxes + delivery fee         the "payable total"

An empty cart costs nothing (no fee either).

Why these numbers: 5% is the GST rate that Indian restaurant services
charge on food. The delivery fee grows with distance, the way delivery
apps price it. The fee does not depend on the subtotal, so removing food
can never make the total go up. The cart's budget rule relies on that.

Budgets are compared with the TOTAL, never only the food subtotal.
"""

import math
from dataclasses import dataclass

BASIS_POINTS_PER_WHOLE = 10_000  # 500 basis points = 5.00%

DEFAULT_TAX_RATE_BASIS_POINTS = 500
DEFAULT_DELIVERY_BASE_PAISE = 2_500  # Rs 25
DEFAULT_DELIVERY_INCLUDED_KM = 3.0
DEFAULT_DELIVERY_PER_KM_PAISE = 700  # Rs 7 per started km beyond the included distance


@dataclass(frozen=True)
class FeePolicy:
    tax_rate_basis_points: int = DEFAULT_TAX_RATE_BASIS_POINTS
    delivery_base_paise: int = DEFAULT_DELIVERY_BASE_PAISE
    delivery_included_km: float = DEFAULT_DELIVERY_INCLUDED_KM
    delivery_per_km_paise: int = DEFAULT_DELIVERY_PER_KM_PAISE

    def __post_init__(self) -> None:
        if not 0 <= self.tax_rate_basis_points <= BASIS_POINTS_PER_WHOLE:
            raise ValueError("tax rate must be between 0% and 100%")
        if self.delivery_base_paise < 0 or self.delivery_per_km_paise < 0:
            raise ValueError("delivery fees cannot be negative")
        if not (math.isfinite(self.delivery_included_km) and self.delivery_included_km >= 0):
            raise ValueError("included distance must be a non-negative number")

    def taxes_paise(self, subtotal_paise: int) -> int:
        """GST on the food, rounded half-up to a whole paisa (integers only)."""
        if subtotal_paise < 0:
            raise ValueError("subtotal cannot be negative")
        return (subtotal_paise * self.tax_rate_basis_points + BASIS_POINTS_PER_WHOLE // 2) // (
            BASIS_POINTS_PER_WHOLE
        )

    def delivery_fee_paise(self, distance_km: float) -> int:
        """Base fee, plus the per-km fee for every STARTED km beyond the
        included distance (3.2 km beyond -> 4 km charged)."""
        if not (math.isfinite(distance_km) and distance_km >= 0):
            raise ValueError("distance must be a non-negative number")
        extra_km = max(0.0, distance_km - self.delivery_included_km)
        # round() first so 0.1 + 0.2 style float noise cannot add a whole km.
        charged_km = math.ceil(round(extra_km, 6))
        return self.delivery_base_paise + charged_km * self.delivery_per_km_paise

    @property
    def tax_rate_percent(self) -> float:
        return self.tax_rate_basis_points / 100

    def describe(self) -> tuple[str, str]:
        """Plain-English (tax, delivery) rules for API responses."""
        base = self.delivery_base_paise / 100
        per_km = self.delivery_per_km_paise / 100
        return (
            f"{self.tax_rate_percent:g}% GST on the food subtotal, rounded to the nearest paisa",
            f"₹{base:g} for the first {self.delivery_included_km:g} km, "
            f"then ₹{per_km:g} for every started km",
        )


@dataclass(frozen=True)
class PriceLine:
    unit_price_paise: int
    quantity: int

    @property
    def total_paise(self) -> int:
        return self.unit_price_paise * self.quantity


@dataclass(frozen=True)
class CartPricing:
    subtotal_paise: int
    taxes_paise: int
    delivery_fee_paise: int

    @property
    def total_paise(self) -> int:
        return self.subtotal_paise + self.taxes_paise + self.delivery_fee_paise


EMPTY_CART_PRICING = CartPricing(0, 0, 0)


def price_cart(lines: list[PriceLine], distance_km: float | None, policy: FeePolicy) -> CartPricing:
    """Price a cart. ``distance_km`` is the delivery distance; it is needed
    (not None) whenever the cart has items."""
    for line in lines:
        if line.unit_price_paise <= 0 or line.quantity <= 0:
            raise ValueError("price and quantity must be positive")
    if not lines:
        return EMPTY_CART_PRICING
    if distance_km is None:
        raise ValueError("a delivery distance is needed to price a non-empty cart")
    subtotal = sum(line.total_paise for line in lines)
    return CartPricing(
        subtotal_paise=subtotal,
        taxes_paise=policy.taxes_paise(subtotal),
        delivery_fee_paise=policy.delivery_fee_paise(distance_km),
    )

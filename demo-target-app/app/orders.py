"""Order domain logic (contains 2 seeded production bugs for Auto-SRE)."""

from __future__ import annotations

from typing import Any

SHIPPING_SURCHARGES: dict[str, float] = {
    "standard": 5.0,
    "express": 15.0,
    "overnight": 30.0,
}


def calculate_average_unit_price(total_amount: float, quantity: int) -> float:
    """Calculate rounded average price per unit for an order.

    BUG 1 (ZeroDivisionError): Does not guard against zero quantity (e.g., cancelled/voided order lines).
    """
    return round(total_amount / quantity, 2)


def _lookup_surcharge(tier: str) -> float:
    return SHIPPING_SURCHARGES.get(tier.lower(), SHIPPING_SURCHARGES["standard"])


def build_shipping_summary(
    order_id: str,
    destination_country: str,
    metadata: dict[str, Any],
) -> dict[str, Any]:
    """Build shipping summary dictionary for an order.

    BUG 2 (KeyError): Assumes optional 'shipping_tier' key always exists in order metadata.
    """
    tier = metadata["shipping_tier"]
    surcharge = _lookup_surcharge(tier)
    return {
        "order_id": order_id,
        "destination_country": destination_country.upper(),
        "shipping_tier": tier,
        "surcharge": surcharge,
    }

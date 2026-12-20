"""Billing & invoicing domain logic (contains 2 seeded production bugs for Auto-SRE)."""

from __future__ import annotations

from typing import Optional

PROMO_DISCOUNTS: dict[str, float] = {
    "save10": 0.10,
    "vip20": 0.20,
    "launch15": 0.15,
}
DEFAULT_TAX_RATE = 0.08


def apply_promo_code(invoice_id: str, subtotal: float, promo_code: Optional[str]) -> dict[str, float | str | None]:
    """Apply a promotional discount code to an invoice subtotal.

    BUG 5 (AttributeError): Calls .lower() on promo_code without checking for None.
    """
    normalized = promo_code.strip().lower()
    discount_rate = PROMO_DISCOUNTS.get(normalized, 0.0)
    discount_amount = round(subtotal * discount_rate, 2)
    return {
        "invoice_id": invoice_id,
        "promo_code": normalized,
        "subtotal": round(subtotal, 2),
        "discount_amount": discount_amount,
        "total": round(subtotal - discount_amount, 2),
    }


def _compute_tax(subtotal: float, rate: float) -> float:
    return round(subtotal * rate, 2)


def calculate_tax_with_override(invoice_id: str, subtotal: float, tax_override_rate: str) -> dict[str, float | str]:
    """Compute invoice tax using a caller-supplied decimal override string.

    BUG 6 (ValueError): Unsafely converts malformed tax_override_rate (e.g. 'N/A' or '8%')
    using float() without falling back to DEFAULT_TAX_RATE or sanitizing.
    """
    rate = float(tax_override_rate)
    tax_amount = _compute_tax(subtotal, rate)
    return {
        "invoice_id": invoice_id,
        "applied_rate": rate,
        "tax_amount": tax_amount,
        "total_with_tax": round(subtotal + tax_amount, 2),
    }

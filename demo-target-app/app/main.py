"""Simulated production FastAPI microservice (Order & Inventory Service)."""

from __future__ import annotations

import logging

from fastapi import FastAPI

from app.billing import apply_promo_code, calculate_tax_with_override
from app.inventory import evaluate_restock_needed, select_next_batch
from app.middleware import AutoSREExceptionMiddleware
from app.models import (
    AveragePriceRequest,
    BatchAllocationRequest,
    PromoDiscountRequest,
    RestockCheckRequest,
    ShippingSummaryRequest,
    TaxOverrideRequest,
)
from app.orders import build_shipping_summary, calculate_average_unit_price

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")

app = FastAPI(
    title="Auto-SRE Demo Target App — Order & Inventory Service",
    version="1.0.0",
)
app.add_middleware(AutoSREExceptionMiddleware)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "UP", "service": "demo-target-app"}


@app.post("/orders/average-unit-price")
def get_average_unit_price(payload: AveragePriceRequest) -> dict[str, float | str]:
    avg = calculate_average_unit_price(payload.total_amount, payload.quantity)
    return {"order_id": payload.order_id, "average_unit_price": avg}


@app.post("/orders/shipping-summary")
def get_shipping_summary(payload: ShippingSummaryRequest) -> dict:
    return build_shipping_summary(
        order_id=payload.order_id,
        destination_country=payload.destination_country,
        metadata=payload.metadata,
    )


@app.post("/inventory/allocate-batch")
def allocate_batch(payload: BatchAllocationRequest) -> dict:
    return select_next_batch(sku=payload.sku, warehouse_batches=payload.warehouse_batches)


@app.post("/inventory/restock-check")
def check_restock(payload: RestockCheckRequest) -> dict:
    return evaluate_restock_needed(
        sku=payload.sku,
        current_stock=payload.current_stock,
        reorder_threshold=payload.reorder_threshold,
    )


@app.post("/billing/apply-promo")
def apply_promo(payload: PromoDiscountRequest) -> dict:
    return apply_promo_code(
        invoice_id=payload.invoice_id,
        subtotal=payload.subtotal,
        promo_code=payload.promo_code,
    )


@app.post("/billing/tax-override")
def tax_override(payload: TaxOverrideRequest) -> dict:
    return calculate_tax_with_override(
        invoice_id=payload.invoice_id,
        subtotal=payload.subtotal,
        tax_override_rate=payload.tax_override_rate,
    )

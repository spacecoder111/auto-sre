"""Pydantic request and response schemas for the Order & Inventory microservice."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class AveragePriceRequest(BaseModel):
    order_id: str
    total_amount: float = Field(..., ge=0.0)
    quantity: int = Field(..., ge=0)


class ShippingSummaryRequest(BaseModel):
    order_id: str
    destination_country: str
    metadata: dict[str, Any] = Field(default_factory=dict)


class BatchAllocationRequest(BaseModel):
    sku: str
    warehouse_batches: list[dict[str, Any]] = Field(default_factory=list)


class RestockCheckRequest(BaseModel):
    sku: str
    current_stock: int
    reorder_threshold: Any


class PromoDiscountRequest(BaseModel):
    invoice_id: str
    subtotal: float = Field(..., ge=0.0)
    promo_code: Optional[str] = None


class TaxOverrideRequest(BaseModel):
    invoice_id: str
    subtotal: float = Field(..., ge=0.0)
    tax_override_rate: str

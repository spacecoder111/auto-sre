"""Inventory domain logic (contains 2 seeded production bugs for Auto-SRE)."""

from __future__ import annotations

from typing import Any


def _sort_batches_by_expiry(batches: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(batches, key=lambda item: item.get("expires_at", "9999-12-31"))


def select_next_batch(sku: str, warehouse_batches: list[dict[str, Any]]) -> dict[str, Any]:
    """Select the earliest-expiring warehouse batch (FEFO) for allocation.

    BUG 3 (IndexError): Indexes [0] without checking whether warehouse_batches is empty.
    """
    ordered = _sort_batches_by_expiry(warehouse_batches)
    selected = ordered[0]
    return {
        "sku": sku,
        "batch_id": selected.get("batch_id"),
        "available_qty": selected.get("qty", 0),
        "expires_at": selected.get("expires_at"),
    }


def evaluate_restock_needed(sku: str, current_stock: int, reorder_threshold: Any) -> dict[str, Any]:
    """Determine whether a SKU has dropped below its reorder threshold.

    BUG 4 (TypeError): Compares int current_stock directly against string reorder_threshold
    when legacy ERP payloads encode numeric thresholds as strings (e.g. "25").
    """
    needs_restock = current_stock < reorder_threshold
    return {
        "sku": sku,
        "current_stock": current_stock,
        "reorder_threshold": reorder_threshold,
        "needs_restock": needs_restock,
    }

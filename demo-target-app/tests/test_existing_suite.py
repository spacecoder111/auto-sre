"""Happy-path regression baseline tests for demo-target-app."""

from fastapi.testclient import TestClient

from app.billing import apply_promo_code, calculate_tax_with_override
from app.inventory import evaluate_restock_needed, select_next_batch
from app.main import app
from app.orders import build_shipping_summary, calculate_average_unit_price

client = TestClient(app)


def test_health_endpoint() -> None:
    resp = client.get("/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "UP"


def test_average_unit_price_happy_path() -> None:
    assert calculate_average_unit_price(150.0, 3) == 50.0


def test_shipping_summary_happy_path() -> None:
    summary = build_shipping_summary("ord-1", "us", {"shipping_tier": "express"})
    assert summary["destination_country"] == "US"
    assert summary["surcharge"] == 15.0


def test_select_next_batch_happy_path() -> None:
    batches = [
        {"batch_id": "b-late", "qty": 10, "expires_at": "2027-06-01"},
        {"batch_id": "b-early", "qty": 5, "expires_at": "2027-01-15"},
    ]
    selected = select_next_batch("SKU-100", batches)
    assert selected["batch_id"] == "b-early"
    assert selected["available_qty"] == 5


def test_restock_check_happy_path() -> None:
    res = evaluate_restock_needed("SKU-100", current_stock=4, reorder_threshold=10)
    assert res["needs_restock"] is True


def test_apply_promo_happy_path() -> None:
    res = apply_promo_code("inv-1", subtotal=200.0, promo_code="VIP20")
    assert res["discount_amount"] == 40.0
    assert res["total"] == 160.0


def test_tax_override_happy_path() -> None:
    res = calculate_tax_with_override("inv-1", subtotal=100.0, tax_override_rate="0.10")
    assert res["tax_amount"] == 10.0
    assert res["total_with_tax"] == 110.0

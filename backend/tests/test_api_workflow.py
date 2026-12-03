"""End-to-end business workflow through the HTTP API only (Phase 9: API integration tests).

The demo story (CLAUDE.md section 11) as one test: a product is set up, sales drain its stock,
monitoring raises an alert, the AI (a scripted fake) recommends an order, a person drafts and
approves the purchase order, the delivery arrives and the alert resolves. Every figure is
checked against what the backend computes; nothing is written to the database directly.
"""

import json
from datetime import datetime, timedelta, timezone

import pytest

from app.ai import recommendation_service
from app.ai.client import FakeLLMClient
from app.core.config import get_settings
from app.services import purchase_order_service

ANSWER = json.dumps({
    "urgency": "IMMEDIATE",
    "recommendation": "Order 120 units of Barcode Scanner now.",
    "suggested_quantity": 120,
    "reasoning": ["10 units left at 3 units/day.", "Supplier lead time is 5 days."],
})


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    monkeypatch.setattr(purchase_order_service, "get_settings",
                        lambda: get_settings().model_copy(update={"po_approvers": "Priya Shah"}))
    fake = FakeLLMClient([ANSWER], prompt_tokens=900, completion_tokens=200)
    monkeypatch.setattr(recommendation_service, "get_llm_client", lambda: fake)
    return fake


def ok(res, status=200):
    assert res.status_code == status, res.text
    return res.json()


def test_replenishment_workflow(client, setup):
    # 1. master data
    supplier = ok(client.post("/api/suppliers", json={
        "name": "ScanTech", "email": "Orders@ScanTech.example", "lead_time_days": 5}), 201)
    assert supplier["email"] == "orders@scantech.example"
    product = ok(client.post("/api/products", json={
        "sku": "bcs-100", "name": "Barcode Scanner", "category": "Hardware", "current_stock": 100,
        "reorder_point": 30, "minimum_stock": 15, "reorder_quantity": 120, "unit_cost": "25.00",
        "supplier_id": supplier["id"]}), 201)
    pid = product["id"]
    assert (product["sku"], product["inventory_status"]) == ("BCS-100", "HEALTHY")

    summary = ok(client.get("/api/inventory"))["summary"]
    assert (summary["total_units"], summary["total_stock_value"], summary["reorder_needed_count"]) == (
        100, "2500.00", 0)
    assert ok(client.get("/api/alerts", params={"unresolved_only": True})) == []

    # 2. ten days of sales (9 units/day) bring stock from 100 to 10
    now = datetime.now(timezone.utc)
    for day in range(10):
        sale = ok(client.post("/api/sales", json={
            "product_id": pid, "quantity_sold": 9, "unit_price": "40.00",
            "sale_date": (now - timedelta(days=day, hours=1)).isoformat()}), 201)
    assert (sale["previous_stock"], sale["current_stock"]) == (19, 10)
    assert sale["sale"]["total_amount"] == "360.00"

    history = ok(client.get("/api/inventory/transactions", params={"product_id": pid}))
    assert len(history) == 11  # opening balance + one STOCK_OUT per sale (audit trail)
    assert sum(t["stock_change"] for t in history) == 10

    analytics = ok(client.get("/api/sales/analytics", params={"product_id": pid}))["products"][0]
    assert (analytics["units_sold_30d"], analytics["average_daily_sales"], analytics["days_remaining"]) == (
        90, "3.00", "3.3")

    # 3. monitoring raised a HIGH low-stock alert as soon as stock reached the minimum
    (alert,) = ok(client.get("/api/alerts", params={"unresolved_only": True}))
    assert (alert["product_sku"], alert["alert_type"], alert["severity"], alert["status"]) == (
        "BCS-100", "LOW_STOCK", "HIGH", "OPEN")
    summary = ok(client.get("/api/inventory"))["summary"]
    assert (summary["low_stock_count"], summary["reorder_needed_count"], summary["replenishment_cost"]) == (
        1, 1, "3000.00")

    # 4. AI recommendation: backend decides risk (10 units < 15 needed during the 5-day lead time)
    rec = ok(client.post("/api/ai/recommendations/generate", json={"product_id": pid}), 201)
    assert (rec["alert_id"], rec["risk_level"], rec["suggested_quantity"], rec["status"]) == (
        alert["id"], "CRITICAL", 120, "PENDING_REVIEW")
    ctx = rec["context"]
    assert (ctx["product"]["current_stock"], ctx["sales"]["units_sold_30d"], ctx["supplier"]["name"]) == (
        10, 90, "ScanTech")
    assert ctx["risk"]["stock_covers_lead_time"] is False
    assert (rec["prompt_tokens"], rec["completion_tokens"]) == (900, 200)
    assert len(setup.calls) == 1
    assert ok(client.get("/api/ai/recommendations", params={"status": "PENDING_REVIEW"}))[0]["id"] == rec["id"]

    # 5. a person drafts the order from the recommendation; stock does not change
    po = ok(client.post("/api/purchase-orders", json={"recommendation_id": rec["id"]}), 201)
    assert (po["status"], po["supplier_name"], po["total_amount"]) == ("DRAFT", "ScanTech", "3000.00")
    assert [(i["quantity"], i["unit_price"], i["total_price"], i["recommendation_id"]) for i in po["items"]] == [
        (120, "25.00", "3000.00", rec["id"])]
    assert ok(client.get(f"/api/ai/recommendations/{rec['id']}"))["status"] == "ACCEPTED"
    assert ok(client.get(f"/api/products/{pid}"))["current_stock"] == 10
    po_summary = ok(client.get("/api/purchase-orders/summary"))
    assert (po_summary["awaiting_decision_count"], po_summary["awaiting_decision_amount"]) == (1, "3000.00")

    # 6. approval: unknown approver refused, an authorised one approves (name matching ignores case/spaces)
    refused = client.patch(f"/api/purchase-orders/{po['id']}/approve", json={"approver": "Someone Else"})
    assert refused.status_code == 403
    approved = ok(client.patch(f"/api/purchase-orders/{po['id']}/approve",
                               json={"approver": "priya   SHAH", "comment": "Urgent"}))
    assert approved["status"] == "APPROVED" and approved["approved_at"] is not None
    assert [(h["from_status"], h["to_status"], h["changed_by"]) for h in approved["status_history"]] == [
        (None, "DRAFT", None), ("DRAFT", "APPROVED", "Priya Shah")]
    assert client.patch(f"/api/purchase-orders/{po['id']}/reject",
                        json={"approver": "Priya Shah", "reason": "Too late"}).status_code == 409
    po_summary = ok(client.get("/api/purchase-orders/summary"))
    assert (po_summary["awaiting_decision_count"], po_summary["approved_count"], po_summary["approved_amount"]) == (
        0, 1, "3000.00")
    # approval does not receive stock: the alert stays open until the delivery is recorded
    assert ok(client.get(f"/api/products/{pid}"))["current_stock"] == 10
    assert ok(client.get(f"/api/alerts/{alert['id']}"))["status"] == "OPEN"

    # 7. delivery recorded against the PO number: stock recovers and the alert resolves itself
    received = ok(client.post("/api/inventory/transactions", json={
        "product_id": pid, "transaction_type": "STOCK_IN", "quantity": 120, "reference": po["po_number"]}), 201)
    assert (received["previous_stock"], received["current_stock"]) == (10, 130)
    resolved = ok(client.get(f"/api/alerts/{alert['id']}"))
    assert resolved["status"] == "RESOLVED" and resolved["resolved_at"] is not None
    assert resolved["product"]["inventory_status"] == "HEALTHY"
    summary = ok(client.get("/api/inventory"))["summary"]
    assert (summary["healthy_count"], summary["reorder_needed_count"], summary["replenishment_cost"],
            summary["total_stock_value"]) == (1, 0, "0.00", "3250.00")
    assert ok(client.get("/api/alerts", params={"unresolved_only": True})) == []
    assert len(setup.calls) == 1  # the LLM was asked exactly once in the whole story

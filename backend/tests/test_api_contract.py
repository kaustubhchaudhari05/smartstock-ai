"""Cross-cutting API contract checks (Phase 9: API integration tests).

These hold for every endpoint at once, so a new or changed route cannot quietly drift from
the documented contract (CLAUDE.md section 7):
- the set of routes is exactly the documented one;
- list endpoints validate paging (skip >= 0, 1 <= limit <= 500);
- unknown ids give 404 with {"detail": "<message>"};
- request bodies reject unknown fields (422), while the same body without them is accepted.
"""

import pytest

from app.main import app
from app.services import purchase_order_service
from app.core.config import get_settings

MISSING = 999_999

DOCUMENTED_ROUTES = {
    ("GET", "/api/health"),
    ("GET", "/api/health/db"),
    ("GET", "/api/health/redis"),
    ("GET", "/api/health/tasks"),
    ("GET", "/api/products"),
    ("GET", "/api/products/{product_id}"),
    ("POST", "/api/products"),
    ("PUT", "/api/products/{product_id}"),
    ("DELETE", "/api/products/{product_id}"),
    ("GET", "/api/suppliers"),
    ("POST", "/api/suppliers"),
    ("PUT", "/api/suppliers/{supplier_id}"),
    ("GET", "/api/inventory"),
    ("GET", "/api/inventory/{product_id}"),
    ("GET", "/api/inventory/transactions"),
    ("POST", "/api/inventory/transactions"),
    ("GET", "/api/sales"),
    ("POST", "/api/sales"),
    ("GET", "/api/sales/analytics"),
    ("GET", "/api/alerts"),
    ("GET", "/api/alerts/{alert_id}"),
    ("PATCH", "/api/alerts/{alert_id}"),
    ("POST", "/api/ai/recommendations/generate"),
    ("GET", "/api/ai/recommendations"),
    ("GET", "/api/ai/recommendations/{recommendation_id}"),
    ("GET", "/api/purchase-orders"),
    ("POST", "/api/purchase-orders"),
    ("GET", "/api/purchase-orders/summary"),
    ("GET", "/api/purchase-orders/{order_id}"),
    ("PATCH", "/api/purchase-orders/{order_id}/approve"),
    ("PATCH", "/api/purchase-orders/{order_id}/reject"),
}

PAGED_LISTS = [
    "/api/products",
    "/api/suppliers",
    "/api/inventory/transactions",
    "/api/sales",
    "/api/alerts",
    "/api/ai/recommendations",
    "/api/purchase-orders",
]


@pytest.fixture(autouse=True)
def approvers(monkeypatch):
    """A known approver, so approve/reject reach the order lookup (403 is checked first)."""
    monkeypatch.setattr(purchase_order_service, "get_settings",
                        lambda: get_settings().model_copy(update={"po_approvers": "Priya Shah"}))


def test_routes_match_the_documented_contract():
    actual = {
        (method, route.path)
        for route in app.routes
        if route.path.startswith("/api")
        for method in route.methods - {"HEAD", "OPTIONS"}
    }
    assert actual - DOCUMENTED_ROUTES == set(), "undocumented endpoint: add it to CLAUDE.md section 7 and here"
    assert DOCUMENTED_ROUTES - actual == set(), "documented endpoint is missing"


@pytest.mark.parametrize("path", PAGED_LISTS)
@pytest.mark.parametrize("params", [{"skip": -1}, {"limit": 0}, {"limit": 501}, {"limit": "x"}])
def test_list_paging_is_validated(client, path, params):
    res = client.get(path, params=params)
    assert res.status_code == 422
    assert isinstance(res.json()["detail"], list)  # FastAPI validation errors name the field


@pytest.mark.parametrize("path", PAGED_LISTS)
def test_list_paging_limits_accepted(client, path):
    assert client.get(path, params={"skip": 0, "limit": 500}).status_code == 200


def test_paging_walks_through_results(client, product, supplier):
    for sku in ("PG-1", "PG-2"):
        client.post("/api/products", json={
            "sku": sku, "name": sku, "category": "Paging", "current_stock": 1, "reorder_point": 0,
            "minimum_stock": 0, "reorder_quantity": 1, "unit_cost": "1.00"})
    pages = [client.get("/api/products", params={"skip": s, "limit": 1}).json() for s in range(4)]
    assert [[p["sku"] for p in page] for page in pages] == [["PG-1"], ["PG-2"], ["WM-001"], []]  # sorted by SKU


NOT_FOUND = [
    ("GET", f"/api/products/{MISSING}", None),
    ("PUT", f"/api/products/{MISSING}", {"name": "X"}),
    ("DELETE", f"/api/products/{MISSING}", None),
    ("PUT", f"/api/suppliers/{MISSING}", {"name": "X"}),
    ("GET", f"/api/inventory/{MISSING}", None),
    ("POST", "/api/inventory/transactions", {"product_id": MISSING, "transaction_type": "STOCK_IN", "quantity": 1}),
    ("POST", "/api/sales", {"product_id": MISSING, "quantity_sold": 1, "unit_price": "1.00"}),
    ("GET", f"/api/sales/analytics?product_id={MISSING}", None),
    ("GET", f"/api/alerts/{MISSING}", None),
    ("PATCH", f"/api/alerts/{MISSING}", {"status": "ACKNOWLEDGED"}),
    ("POST", "/api/ai/recommendations/generate", {"product_id": MISSING}),
    ("GET", f"/api/ai/recommendations/{MISSING}", None),
    ("POST", "/api/purchase-orders", {"recommendation_id": MISSING}),
    ("GET", f"/api/purchase-orders/{MISSING}", None),
    ("PATCH", f"/api/purchase-orders/{MISSING}/approve", {"approver": "Priya Shah"}),
    ("PATCH", f"/api/purchase-orders/{MISSING}/reject", {"approver": "Priya Shah", "reason": "Not needed"}),
]


@pytest.mark.parametrize(("method", "path", "body"), NOT_FOUND, ids=[f"{m} {p}" for m, p, _ in NOT_FOUND])
def test_unknown_ids_are_404_with_a_message(client, method, path, body):
    res = client.request(method, path, json=body)
    assert res.status_code == 404
    detail = res.json()["detail"]
    assert isinstance(detail, str) and str(MISSING) in detail


def write_bodies(product, supplier):
    """(method, path, a body the endpoint accepts) for every endpoint that takes a JSON body."""
    return [
        ("POST", "/api/products", {"sku": "NEW-1", "name": "New", "category": "Test", "current_stock": 5,
                                   "reorder_point": 2, "minimum_stock": 1, "reorder_quantity": 10,
                                   "unit_cost": "1.00"}),
        ("PUT", f"/api/products/{product.id}", {"name": "Renamed"}),
        ("POST", "/api/suppliers", {"name": "New Supplier", "email": "new@supplier.example", "lead_time_days": 3}),
        ("PUT", f"/api/suppliers/{supplier.id}", {"lead_time_days": 4}),
        ("POST", "/api/inventory/transactions", {"product_id": product.id, "transaction_type": "STOCK_IN",
                                                 "quantity": 1}),
        ("POST", "/api/sales", {"product_id": product.id, "quantity_sold": 1, "unit_price": "12.00"}),
        ("PATCH", f"/api/alerts/{MISSING}", {"status": "ACKNOWLEDGED"}),
        ("POST", "/api/ai/recommendations/generate", {"product_id": product.id}),
        ("POST", "/api/purchase-orders", {"supplier_id": supplier.id,
                                          "items": [{"product_id": product.id, "quantity": 5}]}),
        ("PATCH", f"/api/purchase-orders/{MISSING}/approve", {"approver": "Priya Shah"}),
        ("PATCH", f"/api/purchase-orders/{MISSING}/reject", {"approver": "Priya Shah", "reason": "Not needed"}),
    ]


def test_every_write_endpoint_rejects_unknown_fields(client, product, supplier):
    bodies = write_bodies(product, supplier)
    assert len(bodies) == len([r for r in DOCUMENTED_ROUTES if r[0] in {"POST", "PUT", "PATCH"}])
    for method, path, body in bodies:
        res = client.request(method, path, json={**body, "bogus": 1})
        assert res.status_code == 422, (method, path)
        assert any(err["loc"][-1] == "bogus" for err in res.json()["detail"]), (method, path)
        # the same body without the unknown field passes validation (it may still fail later,
        # e.g. 404 for a missing order or 503 with no LLM configured, but never with 422)
        assert client.request(method, path, json=body).status_code != 422, (method, path)


@pytest.mark.parametrize("field", ["inventory_status", "stock_value", "id", "created_at"])
def test_computed_fields_cannot_be_sent(client, field):
    body = {"sku": "RO-1", "name": "Read only", "category": "Test", "current_stock": 1, "reorder_point": 0,
            "minimum_stock": 0, "reorder_quantity": 1, "unit_cost": "1.00", field: "x"}
    assert client.post("/api/products", json=body).status_code == 422

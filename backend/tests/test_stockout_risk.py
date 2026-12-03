from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select

from app.models import InventoryAlert, Product, Sale
from app.repositories import alert_repository
from app.services import alert_service, sales_analytics, stockout_risk_service
from app.services.stockout_risk_service import run_stockout_risk_check
from app.workers import inventory_tasks


def add_sales(db, product, per_day, days=30):
    now = datetime.now(timezone.utc)
    for i in range(days):
        db.add(Sale(product_id=product.id, quantity_sold=per_day, unit_price=Decimal("15.99"),
                    sale_date=now - timedelta(hours=1 + 24 * i)))
    db.commit()


def alerts(db, product, alert_type=None, unresolved=True):
    stmt = select(InventoryAlert).where(InventoryAlert.product_id == product.id)
    if alert_type:
        stmt = stmt.where(InventoryAlert.alert_type == alert_type)
    if unresolved:
        stmt = stmt.where(InventoryAlert.status != "RESOLVED")
    return db.scalars(stmt.order_by(InventoryAlert.id)).all()


@pytest.fixture
def at_risk(db, product):
    """Healthy (30 > reorder point 20) but 5/day x 7-day lead time = 35 units needed."""
    product.current_stock = 30
    db.commit()
    add_sales(db, product, per_day=5)
    return product


def test_healthy_product_that_will_run_out_gets_a_risk_alert(db, at_risk):
    summary = run_stockout_risk_check(db)
    assert (summary.at_risk, summary.alerts_created) == (1, 1)
    (alert,) = alerts(db, at_risk)
    assert (alert.alert_type, alert.severity, alert.status) == ("STOCKOUT_RISK", "HIGH", "OPEN")
    assert alert.message == (
        "Wireless Mouse (WM-001) may run out before a new delivery: 30 units last about 6.0 days "
        "at 5.00 units/day, but the supplier lead time is 7 days (Acme Peripherals; expected demand 35.00 units)."
    )
    # idempotent
    again = run_stockout_risk_check(db)
    assert (again.at_risk, again.alerts_created, again.alerts_updated) == (1, 0, 0)
    assert len(alerts(db, at_risk)) == 1


def test_resolved_when_stock_covers_the_lead_time(db, at_risk, client):
    run_stockout_risk_check(db)
    client.post("/api/inventory/transactions", json={"product_id": at_risk.id, "transaction_type": "STOCK_IN", "quantity": 10})
    summary = run_stockout_risk_check(db)  # 40 units >= 35 needed
    assert (summary.at_risk, summary.alerts_resolved) == (0, 1)
    assert alerts(db, at_risk) == []


def test_falling_to_reorder_point_hands_over_to_low_stock(db, at_risk, client):
    run_stockout_risk_check(db)
    # a sale takes stock to the reorder point: the movement's own check replaces the risk alert
    client.post("/api/sales", json={"product_id": at_risk.id, "quantity_sold": 10, "unit_price": "15.99"})
    assert [(a.alert_type, a.status) for a in alerts(db, at_risk)] == [("LOW_STOCK", "OPEN")]
    (risk,) = alerts(db, at_risk, "STOCKOUT_RISK", unresolved=False)
    assert risk.status == "RESOLVED"


def test_regular_monitoring_keeps_the_risk_alert_while_healthy(db, at_risk):
    run_stockout_risk_check(db)
    summary = alert_service.run_inventory_check(db)  # the 15-minute check
    assert summary.alerts_resolved == 0
    assert [a.alert_type for a in alerts(db, at_risk)] == ["STOCKOUT_RISK"]


def test_deactivation_resolves_the_risk_alert(db, at_risk, client):
    run_stockout_risk_check(db)
    client.delete(f"/api/products/{at_risk.id}")
    assert alerts(db, at_risk) == []


def test_message_follows_changing_demand(db, at_risk):
    run_stockout_risk_check(db)
    add_sales(db, at_risk, per_day=1, days=1)  # one more unit sold in the window
    summary = run_stockout_risk_check(db)
    assert summary.alerts_updated == 1
    assert "5.03 units/day" in alerts(db, at_risk)[0].message


@pytest.mark.parametrize("case", ["no_supplier", "no_sales", "already_low", "slow_seller"])
def test_no_risk_alert(db, product, case):
    product.current_stock = 30
    if case == "no_supplier":
        product.supplier_id = None
        add_sales(db, product, per_day=5)
    elif case == "already_low":
        product.current_stock = 12  # LOW_STOCK: covered by the stock alerts instead
        add_sales(db, product, per_day=5)
    elif case == "slow_seller":
        add_sales(db, product, per_day=1)  # 7 units during the lead time, 30 in stock
    db.commit()
    summary = run_stockout_risk_check(db)
    assert summary.at_risk == 0
    assert alerts(db, product, "STOCKOUT_RISK") == []


def test_alerts_api_filters_the_new_type(client, db, at_risk):
    run_stockout_risk_check(db)
    items = client.get("/api/alerts", params={"alert_type": "STOCKOUT_RISK"}).json()
    assert [(a["product_sku"], a["severity"]) for a in items] == [("WM-001", "HIGH")]


def test_task_runs_the_check(db, at_risk, monkeypatch):
    monkeypatch.setattr(inventory_tasks, "SessionLocal", lambda: nullcontext(db))
    result = inventory_tasks.run_stockout_risk_check.apply().get()
    assert result == {"products_checked": 1, "at_risk": 1, "alerts_created": 1, "alerts_updated": 0, "alerts_resolved": 0}


def test_scheduled_hourly():
    from app.workers.celery_app import celery_app

    entry = celery_app.conf.beat_schedule["stockout-risk-check"]
    assert (entry["task"], entry["schedule"], entry["options"]["expires"]) == (
        "smartstock.run_stockout_risk_check", 3600, 3600)


def test_no_risk_for_inactive_product_or_missing_metrics(db, at_risk):
    metrics = {m.product_id: m for m in sales_analytics.all_product_metrics(db)}[at_risk.id]
    assert stockout_risk_service.desired_risk_alert(at_risk, metrics) is not None
    assert stockout_risk_service.desired_risk_alert(at_risk, None) is None
    at_risk.is_active = False
    assert stockout_risk_service.desired_risk_alert(at_risk, metrics) is None


def test_alert_created_concurrently_is_not_duplicated(db, at_risk, monkeypatch):
    run_stockout_risk_check(db)
    # another run created the alert after this run looked: the unique index rejects the copy
    monkeypatch.setattr(alert_repository, "unresolved_for_product", lambda session, product_id: [])
    summary = run_stockout_risk_check(db)
    assert (summary.at_risk, summary.alerts_created) == (1, 0)
    monkeypatch.undo()
    assert len(alerts(db, at_risk, "STOCKOUT_RISK")) == 1


def test_failed_run_saves_nothing(db, at_risk, supplier, monkeypatch):
    second = Product(sku="RISK-2", name="Second", category="Test", current_stock=30, reorder_point=20,
                     minimum_stock=10, reorder_quantity=50, unit_cost=Decimal("1.00"), supplier=supplier)
    db.add(second)
    db.commit()
    add_sales(db, second, per_day=5)
    real, calls = stockout_risk_service._sync, []

    def fail_on_second(*args):
        calls.append(1)
        if len(calls) == 2:
            raise RuntimeError("boom")
        return real(*args)

    monkeypatch.setattr(stockout_risk_service, "_sync", fail_on_second)
    with pytest.raises(RuntimeError):
        run_stockout_risk_check(db)
    assert db.scalars(select(InventoryAlert).where(InventoryAlert.alert_type == "STOCKOUT_RISK")).all() == []

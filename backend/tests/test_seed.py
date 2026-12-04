"""The sample data loads correctly and still sets up the one-minute demo (CLAUDE.md section 11)."""

from datetime import date, timedelta

import pytest
from sqlalchemy import func, select

from app.models import InventoryTransaction, Product, Sale
from app.seed import DEFAULT_DATA_DIR, seed
from app.services import reorder_service, sales_analytics
from app.services.alert_service import run_inventory_check
from app.services.stockout_risk_service import run_stockout_risk_check

DEMO_SALE = 14  # the live sale shown in the demo


@pytest.fixture
def seeded(db):
    counts = seed(db, DEFAULT_DATA_DIR)
    db.commit()
    return counts


def test_loads_everything(db, seeded):
    assert seeded == {"suppliers": 4, "products": 18, "inventory_transactions": 17, "sales": 809}
    latest = db.scalar(select(func.max(Sale.sale_date)))
    assert latest.date() == date.today() - timedelta(days=1)  # shifted so the windows are current


def test_opening_balances_match_stock(db, seeded):
    for product in db.scalars(select(Product)):
        opened = db.scalar(select(func.coalesce(func.sum(InventoryTransaction.quantity), 0))
                           .where(InventoryTransaction.product_id == product.id))
        assert opened == product.current_stock, product.sku


def test_prices_are_indian_rupee_sized(db, seeded):
    mouse = db.scalars(select(Product).where(Product.sku == "WM-001")).one()
    assert mouse.unit_cost >= 100  # not dollar-sized values shown with a rupee sign
    assert mouse.supplier.phone.startswith("+91")


def test_demo_story_still_works(db, seeded):
    """The hero product starts healthy and quiet, and one demo sale makes it low and CRITICAL."""
    mouse = db.scalars(select(Product).where(Product.sku == "WM-001")).one()
    metrics = {m.product_id: m for m in sales_analytics.all_product_metrics(db)}[mouse.id]
    lead = mouse.supplier.lead_time_days

    # before the demo: healthy, covers the lead time (no stockout-risk alert, so auto-AI stays quiet)
    assert reorder_service.classify_stock(mouse.current_stock, mouse.reorder_point) == "HEALTHY"
    run_inventory_check(db)
    assert run_stockout_risk_check(db).alerts_created == 0
    assert metrics.trend == "INCREASING"

    # the demo sale: below the reorder point (a MEDIUM alert, which auto-AI leaves for the presenter)
    after = mouse.current_stock - DEMO_SALE
    assert mouse.minimum_stock < after <= mouse.reorder_point
    demand = reorder_service.lead_time_demand(metrics.average_daily_sales, lead)
    covers = reorder_service.covers_lead_time(after, demand)
    assert covers is False
    risk = reorder_service.assess_risk(after, mouse.reorder_point, mouse.minimum_stock, covers)
    assert risk == "CRITICAL"

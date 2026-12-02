"""Stockout-risk watch (Phase 8, hourly): a predictive alert from sales data.

A product gets one unresolved STOCKOUT_RISK alert (severity HIGH) when all of these hold:
    - it is active and still HEALTHY (above its reorder point; otherwise a LOW_STOCK /
      OUT_OF_STOCK alert already covers it),
    - it has a supplier (whose lead time is known) and sales in the last 30 days,
    - its current stock does not cover the expected demand during the supplier lead time
      (average daily demand x lead time, the same rule the AI risk assessment uses).
The alert is updated while the condition holds and resolved when it no longer does.
Everything is deterministic backend logic; no LLM is involved.
"""

from dataclasses import dataclass
from datetime import datetime, timezone

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import AlertSeverity, AlertStatus, AlertType, InventoryAlert, Product
from app.repositories import alert_repository
from app.schemas.sales_analytics import ProductSalesMetrics
from app.services import reorder_service, sales_analytics
from app.services.alert_service import UNIQUE_UNRESOLVED_INDEX

RISK = AlertType.STOCKOUT_RISK.value


@dataclass
class StockoutRiskSummary:
    products_checked: int = 0
    at_risk: int = 0
    alerts_created: int = 0
    alerts_updated: int = 0
    alerts_resolved: int = 0


def desired_risk_alert(product: Product, metrics: ProductSalesMetrics | None) -> tuple[AlertSeverity, str] | None:
    """(severity, message) if the product should have a STOCKOUT_RISK alert, else None. Pure."""
    if not product.is_active or metrics is None:
        return None
    if reorder_service.classify_stock(product.current_stock, product.reorder_point) != (
        reorder_service.InventoryStatus.HEALTHY
    ):
        return None
    supplier = product.supplier
    if supplier is None:
        return None
    expected = reorder_service.lead_time_demand(metrics.average_daily_sales, supplier.lead_time_days)
    if reorder_service.covers_lead_time(product.current_stock, expected) is not False:
        return None  # covered, or unknown (no recent sales)
    return (
        AlertSeverity.HIGH,
        f"{product.name} ({product.sku}) may run out before a new delivery: "
        f"{product.current_stock} units last about {metrics.days_remaining} days at "
        f"{metrics.average_daily_sales} units/day, but the supplier lead time is "
        f"{supplier.lead_time_days} days ({supplier.name}; expected demand {expected} units).",
    )


def _sync(db: Session, product: Product, desired: tuple[AlertSeverity, str] | None,
          summary: StockoutRiskSummary, now: datetime) -> None:
    existing = [a for a in alert_repository.unresolved_for_product(db, product.id) if a.alert_type == RISK]
    if desired is None:
        for alert in existing:
            alert.status, alert.resolved_at = AlertStatus.RESOLVED.value, now
            summary.alerts_resolved += 1
        return
    severity, message = desired
    summary.at_risk += 1
    if existing:
        alert = existing[0]
        if alert.severity != severity.value or alert.message != message:
            alert.severity, alert.message = severity.value, message
            summary.alerts_updated += 1
        return
    try:
        with db.begin_nested():
            db.add(InventoryAlert(product_id=product.id, alert_type=RISK, severity=severity.value, message=message))
        summary.alerts_created += 1
    except IntegrityError as exc:
        if UNIQUE_UNRESOLVED_INDEX not in str(exc.orig):
            raise
        # created concurrently by another run: nothing to do


def run_stockout_risk_check(db: Session, as_of: datetime | None = None) -> StockoutRiskSummary:
    """Check every product against its sales and commit. Run hourly by Celery beat."""
    as_of = as_of or sales_analytics.now_utc()
    now = datetime.now(timezone.utc)
    summary = StockoutRiskSummary()
    try:
        # One aggregate query for all active products' sales metrics.
        metrics = {m.product_id: m for m in sales_analytics.all_product_metrics(db, as_of=as_of)}
        for product in alert_repository.all_products(db):
            summary.products_checked += 1
            _sync(db, product, desired_risk_alert(product, metrics.get(product.id)), summary, now)
        db.commit()
    except Exception:
        db.rollback()
        raise
    return summary

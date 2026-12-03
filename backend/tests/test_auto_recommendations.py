import json
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import func, select

from app.ai import auto_recommendation_service as auto
from app.ai.client import FakeLLMClient, LLMInvalidResponseError, LLMRateLimitError, LLMTimeoutError
from app.core.config import get_settings
from app.models import AIRecommendation, InventoryAlert, Product, Sale
from app.services import alert_service
from app.services.exceptions import BusinessRuleError
from app.workers import inventory_tasks

ANSWER = json.dumps({
    "urgency": "IMMEDIATE",
    "recommendation": "Order 10 units today.",
    "suggested_quantity": 10,
    "reasoning": ["Stock is at or below the minimum."],
})


class FakeBudget:
    def __init__(self, limit: int):
        self.limit, self.used = limit, 0

    def try_consume(self) -> bool:
        self.used += 1
        return self.used <= self.limit


def make_product(db, supplier, sku, stock, reorder_point=20, minimum_stock=10):
    p = Product(sku=sku, name=f"Product {sku}", category="Test", current_stock=stock,
                reorder_point=reorder_point, minimum_stock=minimum_stock, reorder_quantity=50,
                unit_cost=Decimal("2.00"), supplier=supplier)
    db.add(p)
    db.flush()
    now = datetime.now(timezone.utc)
    for i in range(10):
        db.add(Sale(product_id=p.id, quantity_sold=2, unit_price=Decimal("3.00"),
                    sale_date=now - timedelta(hours=1 + 24 * i)))
    alert_service.check_product(db, p)
    db.commit()
    return p


@pytest.fixture
def products(db, supplier):
    """CRITICAL (out of stock), HIGH (at minimum) and MEDIUM (low, above minimum) alerts."""
    return {
        "critical": make_product(db, supplier, "AUTO-OUT", 0),
        "high": make_product(db, supplier, "AUTO-HIGH", 8),
        "medium": make_product(db, supplier, "AUTO-MED", 15),
    }


def alert_of(db, product):
    return db.scalars(select(InventoryAlert).where(InventoryAlert.product_id == product.id)).one()


def recs(db):
    return db.scalars(select(AIRecommendation).order_by(AIRecommendation.id)).all()


def run(db, fake, budget=None):
    return auto.run_auto_recommendations(db, llm=fake, budget=budget or FakeBudget(20))


def test_generates_for_critical_then_high_only(db, products):
    fake = FakeLLMClient([ANSWER])
    summary = run(db, fake)
    assert (summary.eligible, summary.generated, summary.failed, summary.stopped) == (2, 2, 0, None)
    saved = recs(db)
    assert [r.product_id for r in saved] == [products["critical"].id, products["high"].id]  # most severe first
    assert [r.alert_id for r in saved] == [alert_of(db, products["critical"]).id, alert_of(db, products["high"]).id]
    assert {r.status for r in saved} == {"PENDING_REVIEW"}  # a person still decides
    assert {r.risk_level for r in saved} >= {"CRITICAL"}


def test_one_call_per_alert(db, products):
    run(db, FakeLLMClient([ANSWER]))
    fake = FakeLLMClient([ANSWER])
    summary = run(db, fake)
    assert (summary.eligible, summary.generated, fake.calls) == (0, 0, [])


def test_accepted_recommendation_is_not_repeated(db, products, client):
    run(db, FakeLLMClient([ANSWER]))
    first = recs(db)[0]
    client.post("/api/purchase-orders", json={"recommendation_id": first.id})  # drafted -> ACCEPTED
    # the alert stays open until stock arrives, but it already had its recommendation
    assert run(db, FakeLLMClient([ANSWER])).eligible == 0


def test_product_with_pending_review_is_skipped(db, products):
    # A recommendation waiting for review that is NOT linked to the alert: only the
    # "product has a pending recommendation" rule can exclude the CRITICAL alert here.
    db.add(AIRecommendation(
        product_id=products["critical"].id, alert_id=None, recommendation="Order.", suggested_quantity=5,
        risk_level="CRITICAL", urgency="IMMEDIATE", reasoning="r", model_name="fake",
        prompt_version="test", context={}))
    db.commit()
    summary = run(db, FakeLLMClient([ANSWER]))
    assert (summary.eligible, summary.generated) == (1, 1)
    assert [r.product_id for r in recs(db)[1:]] == [products["high"].id]


def test_daily_limit(db, products):
    budget = FakeBudget(limit=1)
    summary = run(db, FakeLLMClient([ANSWER]), budget)
    assert (summary.generated, summary.stopped) == (1, "daily_limit")
    assert len(recs(db)) == 1


def test_rate_limit_stops_the_run_and_retries_next_time(db, products):
    fake = FakeLLMClient([LLMRateLimitError("slow down")])
    summary = run(db, fake)
    assert (summary.generated, summary.failed, summary.stopped, len(fake.calls)) == (0, 1, "rate_limited", 1)
    assert recs(db) == []
    assert run(db, FakeLLMClient([ANSWER])).generated == 2  # still eligible on the next run


def test_other_failures_continue_with_the_next_alert(db, products):
    fake = FakeLLMClient([LLMTimeoutError("t"), ANSWER])
    summary = run(db, fake)
    assert (summary.generated, summary.failed, summary.stopped) == (1, 1, None)
    assert [r.product_id for r in recs(db)] == [products["high"].id]


def test_invalid_answers_count_as_failures(db, products):
    summary = run(db, FakeLLMClient([LLMInvalidResponseError("bad")]))
    assert (summary.generated, summary.failed) == (0, 2)


def test_disabled(db, products, monkeypatch):
    monkeypatch.setattr(auto, "get_settings", lambda: get_settings().model_copy(update={"ai_auto_enabled": False}))
    fake = FakeLLMClient([ANSWER])
    assert run(db, fake).stopped == "disabled" and fake.calls == []


def test_no_api_key_is_a_quiet_stop(db, products):
    # without an injected client the configured one is used; conftest makes it "not configured"
    summary = auto.run_auto_recommendations(db, budget=FakeBudget(20))
    assert (summary.eligible, summary.stopped, summary.generated) == (2, "not_configured", 0)


def test_nothing_eligible_needs_no_client(db, product):
    summary = auto.run_auto_recommendations(db, budget=FakeBudget(20))  # no alerts at all
    assert (summary.eligible, summary.stopped) == (0, None)


def test_inactive_products_are_excluded(db, products, client):
    client.delete(f"/api/products/{products['critical'].id}")  # resolves its alert too
    summary = run(db, FakeLLMClient([ANSWER]))
    assert [r.product_id for r in recs(db)] == [products["high"].id] and summary.eligible == 1


def test_redis_daily_budget():
    class FakeRedis:
        def __init__(self):
            self.values, self.ttl = {}, {}

        def incr(self, key):
            self.values[key] = self.values.get(key, 0) + 1
            return self.values[key]

        def expire(self, key, seconds):
            self.ttl[key] = seconds

    r = FakeRedis()
    budget = auto.RedisDailyBudget(limit=2, client=r)
    assert [budget.try_consume() for _ in range(3)] == [True, True, False]
    (key,) = r.values
    assert key.startswith("smartstock:ai_auto_calls:") and r.ttl[key] == 2 * 24 * 3600


def test_monitoring_tasks_queue_the_ai_follow_up(db, product, monkeypatch, queued_followups):
    monkeypatch.setattr(inventory_tasks, "SessionLocal", lambda: nullcontext(db))
    inventory_tasks.run_inventory_check.apply().get()
    inventory_tasks.run_stockout_risk_check.apply().get()
    assert queued_followups == ["auto", "auto"]


def test_auto_task(db, products, monkeypatch):
    monkeypatch.setattr(inventory_tasks, "SessionLocal", lambda: nullcontext(db))
    fake = FakeLLMClient([ANSWER])
    monkeypatch.setattr(auto.recommendation_service, "get_llm_client", lambda: fake)
    monkeypatch.setattr(auto, "RedisDailyBudget", lambda limit: FakeBudget(limit))
    result = inventory_tasks.run_auto_recommendations.apply().get()
    assert result == {"eligible": 2, "generated": 2, "failed": 0, "skipped": 0, "stopped": None}
    assert db.scalar(select(func.count()).select_from(AIRecommendation)) == 2


def test_one_new_recommendation_per_product_per_run(db, products):
    # a second eligible HIGH alert for the out-of-stock product (inserted directly)
    db.add(InventoryAlert(product_id=products["critical"].id, alert_type="STOCKOUT_RISK", severity="HIGH",
                          message="test"))
    db.commit()
    fake = FakeLLMClient([ANSWER])
    summary = run(db, fake)
    assert (summary.eligible, summary.generated, summary.skipped) == (3, 2, 1)
    assert len(fake.calls) == 2
    assert sorted(r.product_id for r in recs(db)) == sorted([products["critical"].id, products["high"].id])


def test_alert_resolved_meanwhile_is_skipped(db, products, monkeypatch):
    real = auto.recommendation_service.generate_recommendation

    def resolved_for_critical(session, product_id, **kwargs):
        if product_id == products["critical"].id:
            raise BusinessRuleError("Alert is already resolved")
        return real(session, product_id, **kwargs)

    monkeypatch.setattr(auto.recommendation_service, "generate_recommendation", resolved_for_critical)
    summary = run(db, FakeLLMClient([ANSWER]))
    assert (summary.generated, summary.skipped, summary.failed, summary.stopped) == (1, 1, 0, None)
    assert [r.product_id for r in recs(db)] == [products["high"].id]

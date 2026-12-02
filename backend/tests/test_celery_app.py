from app.core.config import get_settings
from app.workers import inventory_tasks
from app.workers.celery_app import celery_app


def test_celery_configuration():
    conf = celery_app.conf
    assert conf.broker_url == get_settings().redis_url
    assert conf.result_backend == get_settings().redis_url
    assert (conf.task_serializer, conf.accept_content) == ("json", ["json"])
    assert conf.task_acks_late is True and conf.worker_prefetch_multiplier == 1
    assert conf.timezone == "UTC"


def test_ping_task_is_registered_and_runs():
    assert "smartstock.ping" in celery_app.tasks
    # apply() runs the task in-process, without a broker
    assert inventory_tasks.ping.apply().get() == "pong"


def test_inventory_check_is_scheduled_every_15_minutes():
    entry = celery_app.conf.beat_schedule["inventory-check"]
    assert entry["task"] == "smartstock.run_inventory_check"
    assert entry["schedule"] == 15 * 60 == get_settings().monitor_interval_minutes * 60
    assert entry["options"]["expires"] == 15 * 60  # a missed run is replaced, not queued up


def test_inventory_check_task_syncs_alerts(db, product, monkeypatch):
    from contextlib import nullcontext

    from sqlalchemy import select

    from app.models import InventoryAlert

    # The task opens its own session; give it the test session (rolled back after the test).
    monkeypatch.setattr(inventory_tasks, "SessionLocal", lambda: nullcontext(db))
    # The fixture product (12 in stock, reorder point 20) was inserted without an alert.
    assert db.scalars(select(InventoryAlert)).all() == []

    first = inventory_tasks.run_inventory_check.apply().get()
    assert first == {"products_checked": 1, "alerts_created": 1, "alerts_updated": 0, "alerts_resolved": 0}
    (alert,) = db.scalars(select(InventoryAlert)).all()
    assert (alert.alert_type, alert.status) == ("LOW_STOCK", "OPEN")

    # Idempotent: running again changes nothing.
    second = inventory_tasks.run_inventory_check.apply().get()
    assert second == {"products_checked": 1, "alerts_created": 0, "alerts_updated": 0, "alerts_resolved": 0}

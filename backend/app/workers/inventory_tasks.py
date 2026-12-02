"""Background tasks for inventory monitoring (Phase 8).

The scheduled check reuses `alert_service.run_inventory_check()` (also behind
`python -m app.monitor`): it is idempotent, so running it again only re-syncs alerts.
"""

import logging
import time
from dataclasses import asdict
from typing import Any

from app.ai import auto_recommendation_service
from app.core.database import SessionLocal
from app.services import alert_service, stockout_risk_service
from app.workers.celery_app import celery_app
from app.workers.locks import single_run

logger = logging.getLogger(__name__)

# A run can never outlive the hard time limit, so its lock expires with it.
LOCK_TTL_SECONDS = int(celery_app.conf.task_time_limit)
SKIPPED = {"status": "skipped", "reason": "already_running"}


@celery_app.task(name="smartstock.ping")
def ping() -> str:
    """Round-trip check: proves a worker is consuming the queue and results come back."""
    return "pong"


@celery_app.task(name="smartstock.run_inventory_check")
def run_inventory_check() -> dict[str, Any]:
    """Check every product and create / update / resolve stock alerts (scheduled by beat)."""
    started = time.monotonic()
    with single_run("inventory_check", LOCK_TTL_SECONDS) as acquired:
        if not acquired:
            return SKIPPED
        with SessionLocal() as db:
            summary = asdict(alert_service.run_inventory_check(db))
    logger.info(
        "inventory_check products=%(products_checked)s created=%(alerts_created)s "
        "updated=%(alerts_updated)s resolved=%(alerts_resolved)s in %(seconds).2fs",
        {**summary, "seconds": time.monotonic() - started},
    )
    run_auto_recommendations.delay()  # serious alerts may need an AI recommendation
    return summary


@celery_app.task(name="smartstock.run_stockout_risk_check")
def run_stockout_risk_check() -> dict[str, Any]:
    """Hourly: raise / update / resolve STOCKOUT_RISK alerts from live sales analytics."""
    started = time.monotonic()
    with single_run("stockout_risk_check", LOCK_TTL_SECONDS) as acquired:
        if not acquired:
            return SKIPPED
        with SessionLocal() as db:
            summary = asdict(stockout_risk_service.run_stockout_risk_check(db))
    logger.info(
        "stockout_risk_check products=%(products_checked)s at_risk=%(at_risk)s "
        "created=%(alerts_created)s updated=%(alerts_updated)s resolved=%(alerts_resolved)s "
        "in %(seconds).2fs",
        {**summary, "seconds": time.monotonic() - started},
    )
    run_auto_recommendations.delay()  # serious alerts may need an AI recommendation
    return summary


@celery_app.task(name="smartstock.run_auto_recommendations")
def run_auto_recommendations() -> dict[str, Any]:
    """AI recommendations for CRITICAL / HIGH alerts without one (option A, daily cap).
    Not idempotent while running (two runs would ask the AI twice), hence the lock."""
    with single_run("auto_recommendations", LOCK_TTL_SECONDS) as acquired:
        if not acquired:
            return SKIPPED
        with SessionLocal() as db:
            summary = asdict(auto_recommendation_service.run_auto_recommendations(db))
    logger.info(
        "auto_recommendations eligible=%(eligible)s generated=%(generated)s failed=%(failed)s "
        "skipped=%(skipped)s stopped=%(stopped)s",
        summary,
    )
    return summary

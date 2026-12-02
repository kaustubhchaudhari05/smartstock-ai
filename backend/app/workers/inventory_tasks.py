"""Background tasks for inventory monitoring (Phase 8).

The scheduled check reuses `alert_service.run_inventory_check()` (also behind
`python -m app.monitor`): it is idempotent, so running it again only re-syncs alerts.
"""

import logging
import time
from dataclasses import asdict
from typing import Any

import redis
from sqlalchemy.exc import DisconnectionError, InterfaceError, OperationalError

from app.ai import auto_recommendation_service
from app.core.database import SessionLocal
from app.services import alert_service, stockout_risk_service
from app.workers.celery_app import celery_app
from app.workers import task_status
from app.workers.locks import single_run

logger = logging.getLogger(__name__)

# A run can never outlive the hard time limit, so its lock expires with it.
LOCK_TTL_SECONDS = int(celery_app.conf.task_time_limit)
SKIPPED = {"status": "skipped", "reason": "already_running"}

# Temporary infrastructure problems worth retrying; anything else (a bug, bad data) is not.
TRANSIENT_ERRORS = (
    OperationalError,  # database unreachable / connection dropped
    DisconnectionError,
    InterfaceError,
    redis.ConnectionError,
    redis.TimeoutError,
)


class MonitoredTask(celery_app.Task):
    """Retries transient failures with exponential backoff and records every outcome.

    Backoff: about 30 s, 60 s, 120 s (random jitter up to that, capped at 300 s), 3 retries.
    The single-run lock is released before a retry is scheduled (it is a context manager).
    """

    autoretry_for = TRANSIENT_ERRORS
    max_retries = 3
    retry_backoff = 30
    retry_backoff_max = 300
    retry_jitter = True

    def on_success(self, retval, task_id, args, kwargs):
        task_status.record(self.name, "skipped" if retval == SKIPPED else "success")

    def on_retry(self, exc, task_id, args, kwargs, einfo):
        # Exception type only: messages can contain connection details.
        logger.warning("task %s retrying after %s (attempt %s)", self.name, type(exc).__name__,
                       self.request.retries + 1)
        task_status.record(self.name, "retrying", exc)

    def on_failure(self, exc, task_id, args, kwargs, einfo):
        logger.error("task %s failed: %s", self.name, type(exc).__name__)
        task_status.record(self.name, "failure", exc)


@celery_app.task(name="smartstock.ping")
def ping() -> str:
    """Round-trip check: proves a worker is consuming the queue and results come back."""
    return "pong"


@celery_app.task(name="smartstock.run_inventory_check", base=MonitoredTask)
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


@celery_app.task(name="smartstock.run_stockout_risk_check", base=MonitoredTask)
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


@celery_app.task(name="smartstock.run_auto_recommendations", base=MonitoredTask)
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

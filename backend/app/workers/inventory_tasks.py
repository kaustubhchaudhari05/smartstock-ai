"""Background tasks for inventory monitoring (Phase 8).

The scheduled check reuses `alert_service.run_inventory_check()` (also behind
`python -m app.monitor`): it is idempotent, so running it again only re-syncs alerts.
"""

import logging
import time
from dataclasses import asdict

from app.core.database import SessionLocal
from app.services import alert_service
from app.workers.celery_app import celery_app

logger = logging.getLogger(__name__)


@celery_app.task(name="smartstock.ping")
def ping() -> str:
    """Round-trip check: proves a worker is consuming the queue and results come back."""
    return "pong"


@celery_app.task(name="smartstock.run_inventory_check")
def run_inventory_check() -> dict[str, int]:
    """Check every product and create / update / resolve stock alerts (scheduled by beat)."""
    started = time.monotonic()
    with SessionLocal() as db:
        summary = asdict(alert_service.run_inventory_check(db))
    logger.info(
        "inventory_check products=%(products_checked)s created=%(alerts_created)s "
        "updated=%(alerts_updated)s resolved=%(alerts_resolved)s in %(seconds).2fs",
        {**summary, "seconds": time.monotonic() - started},
    )
    return summary

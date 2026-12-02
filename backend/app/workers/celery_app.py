"""Celery application (Phase 8 background automation).

Redis is both the broker (task queue) and the result store. Workers run in Docker
(`worker` service): Celery does not support Windows, but the app can be imported anywhere,
so tasks can be sent from Windows tools and tests.

    celery -A app.workers.celery_app worker --loglevel=INFO
    celery -A app.workers.celery_app beat --loglevel=INFO   (scheduler, one instance only)
"""

from celery import Celery

from app.core.config import get_settings
from app.core.logging_config import configure_logging

settings = get_settings()
configure_logging()

celery_app = Celery(
    "smartstock",
    broker=settings.redis_url,
    backend=settings.redis_url,
    include=["app.workers.inventory_tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    # Acknowledge a task only after it finished, so a crashed worker's task is redelivered.
    task_acks_late=True,
    task_reject_on_worker_lost=True,
    # One task at a time per worker process: tasks are few but can be slow (LLM calls).
    worker_prefetch_multiplier=1,
    # Results are only kept briefly (for checks and debugging).
    result_expires=3600,
    broker_connection_retry_on_startup=True,
    # Hard stop for a stuck task (the LLM client has its own shorter timeouts).
    task_time_limit=600,
    task_soft_time_limit=540,
)

# Periodic tasks, sent by the `beat` service (exactly one beat process must run).
celery_app.conf.beat_schedule = {
    "inventory-check": {
        "task": "smartstock.run_inventory_check",
        "schedule": settings.monitor_interval_minutes * 60.0,
        # A check that could not start within one interval is superseded by the next one.
        "options": {"expires": settings.monitor_interval_minutes * 60.0},
    },
    "stockout-risk-check": {
        "task": "smartstock.run_stockout_risk_check",
        "schedule": settings.stockout_check_interval_minutes * 60.0,
        "options": {"expires": settings.stockout_check_interval_minutes * 60.0},
    },
}

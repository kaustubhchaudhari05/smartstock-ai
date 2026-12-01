"""Background tasks for inventory monitoring (scheduled tasks are added in the next steps)."""

from app.workers.celery_app import celery_app


@celery_app.task(name="smartstock.ping")
def ping() -> str:
    """Round-trip check: proves a worker is consuming the queue and results come back."""
    return "pong"

"""Health of the background tasks, from their recorded outcomes (see app.workers.task_status)."""

from datetime import datetime, timedelta, timezone

from app.schemas.task_health import TaskHealth, TasksHealth
from app.workers import task_status
from app.workers.celery_app import celery_app

# Tasks queued by other tasks rather than by beat (no schedule to be overdue against).
TRIGGERED_TASKS = ["smartstock.run_auto_recommendations"]
OVERDUE_AFTER_INTERVALS = 2


def _time(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value else None


def get_tasks_health(now: datetime | None = None) -> TasksHealth:
    now = now or datetime.now(timezone.utc)
    scheduled = {e["task"]: int(e["schedule"] // 60) for e in celery_app.conf.beat_schedule.values()}
    tasks = []
    for name, minutes in [*scheduled.items(), *((t, None) for t in TRIGGERED_TASKS)]:
        raw = task_status.read(name)
        last_success = _time(raw.get("last_success_at"))
        overdue = None
        if minutes is not None and raw:
            limit = timedelta(minutes=minutes * OVERDUE_AFTER_INTERVALS)
            overdue = last_success is None or now - last_success > limit
        tasks.append(TaskHealth(
            task=name,
            schedule_minutes=minutes,
            last_status=raw.get("last_status"),
            last_run_at=_time(raw.get("last_run_at")),
            last_success_at=last_success,
            last_failure_at=_time(raw.get("last_failure_at")),
            last_error=raw.get("last_error") or None,
            overdue=overdue,
        ))
    if any(t.overdue or t.last_status == "failure" for t in tasks):
        status = "degraded"
    elif any(t.schedule_minutes is not None and t.last_run_at is None for t in tasks):
        status = "unknown"
    else:
        status = "ok"
    return TasksHealth(status=status, tasks=tasks)

"""Last-run bookkeeping for background tasks (Phase 8: failure handling and visibility).

Each task outcome is written to a Redis hash `smartstock:task_status:<task name>`:
    last_status      success | skipped | retrying | failure
    last_run_at      ISO time of the latest outcome
    last_success_at  ISO time of the latest success (skipped runs do not count)
    last_failure_at  ISO time of the latest final failure
    last_error       exception class name only (never messages: they can contain data or URLs);
                     cleared by the next success
Recording is best effort: a Redis problem never fails the task itself.
"""

import logging
from datetime import datetime, timezone

import redis

from app.core.redis import get_redis

logger = logging.getLogger(__name__)

STATUS_PREFIX = "smartstock:task_status:"


def record(task_name: str, status: str, error: BaseException | None = None) -> None:
    now = datetime.now(timezone.utc).isoformat()
    fields = {"last_status": status, "last_run_at": now}
    if status == "success":
        fields["last_success_at"] = now
        fields["last_error"] = ""  # a success clears the previous error
    if status == "failure":
        fields["last_failure_at"] = now
    if error is not None:
        fields["last_error"] = type(error).__name__
    try:
        get_redis().hset(STATUS_PREFIX + task_name, mapping=fields)
    except redis.RedisError:
        logger.warning("could not record status of task %s", task_name)


def read(task_name: str) -> dict[str, str]:
    return get_redis().hgetall(STATUS_PREFIX + task_name)

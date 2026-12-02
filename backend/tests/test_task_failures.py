from contextlib import nullcontext
from datetime import datetime, timedelta, timezone

import redis
from sqlalchemy.exc import OperationalError

from app.services import alert_service, task_health_service
from app.workers import inventory_tasks, task_status
from app.workers.locks import LOCK_PREFIX

NAME = "smartstock.run_inventory_check"


def status_of(lock_redis, name=NAME):
    return lock_redis.hashes.get(task_status.STATUS_PREFIX + name, {})


def use_db(monkeypatch, db):
    monkeypatch.setattr(inventory_tasks, "SessionLocal", lambda: nullcontext(db))


def test_transient_database_error_is_retried(db, monkeypatch, lock_redis, queued_followups):
    """A database outage is retried (1 + 3 attempts). In tests Celery runs retries at once;
    a worker waits ~30 s / 60 s / 120 s between them."""
    use_db(monkeypatch, db)
    attempts = []

    def db_down(_db):
        attempts.append(1)
        raise OperationalError("SELECT 1", {}, Exception("connection to server at db:5432 failed, password=x"))

    monkeypatch.setattr(alert_service, "run_inventory_check", db_down)
    result = inventory_tasks.run_inventory_check.apply()
    assert len(attempts) == 4  # first try + max_retries
    assert result.state == "FAILURE"  # still down after the last retry
    st = status_of(lock_redis)
    assert (st["last_status"], st["last_error"]) == ("failure", "OperationalError")
    assert "password" not in str(st)  # only the exception type is kept
    assert lock_redis.values == {}  # lock released after every attempt
    assert queued_followups == []  # no AI follow-up for a failed check


def test_recovers_when_the_database_comes_back(db, monkeypatch, lock_redis):
    use_db(monkeypatch, db)
    real = alert_service.run_inventory_check
    attempts = []

    def flaky(session):
        attempts.append(1)
        if len(attempts) == 1:
            raise OperationalError("SELECT 1", {}, Exception("server closed the connection"))
        return real(session)

    monkeypatch.setattr(alert_service, "run_inventory_check", flaky)
    result = inventory_tasks.run_inventory_check.apply()
    assert (len(attempts), result.state) == (2, "SUCCESS")
    st = status_of(lock_redis)
    assert st["last_status"] == "success"
    assert st["last_error"] == ""  # the success cleared the retry's error
    assert task_health_service.get_tasks_health().tasks[0].last_error is None


def test_bug_is_not_retried_and_recorded_as_failure(db, monkeypatch, lock_redis, caplog):
    use_db(monkeypatch, db)
    attempts = []

    def bug(_db):
        attempts.append(1)
        raise ValueError("unexpected data for product WM-001")

    monkeypatch.setattr(alert_service, "run_inventory_check", bug)
    result = inventory_tasks.run_inventory_check.apply()
    assert (len(attempts), result.state) == (1, "FAILURE")  # not retried
    st = status_of(lock_redis)
    assert (st["last_status"], st["last_error"]) == ("failure", "ValueError")
    assert "last_failure_at" in st and "last_success_at" not in st
    # Our own log line carries the type only (Celery separately logs the traceback for debugging).
    ours = [r.getMessage() for r in caplog.records if r.name == "app.workers.inventory_tasks"]
    assert ours == ["task smartstock.run_inventory_check failed: ValueError"]
    assert lock_redis.values == {}


def test_success_and_skip_are_recorded(db, monkeypatch, lock_redis):
    use_db(monkeypatch, db)
    inventory_tasks.run_inventory_check.apply()
    first = status_of(lock_redis)
    assert first["last_status"] == "success" and "last_success_at" in first

    lock_redis.values[LOCK_PREFIX + "inventory_check"] = "another-run"
    inventory_tasks.run_inventory_check.apply()
    second = status_of(lock_redis)
    assert second["last_status"] == "skipped"
    assert second["last_success_at"] == first["last_success_at"]  # a skip is not a success


def test_retry_policy():
    for task in (inventory_tasks.run_inventory_check, inventory_tasks.run_stockout_risk_check,
                 inventory_tasks.run_auto_recommendations):
        assert (task.max_retries, task.retry_backoff, task.retry_backoff_max, task.retry_jitter) == (3, 30, 300, True)
        assert OperationalError in task.autoretry_for and redis.ConnectionError in task.autoretry_for
        assert ValueError not in task.autoretry_for


def test_recording_never_breaks_the_task(monkeypatch):
    class DownRedis:
        def hset(self, *a, **k):
            raise redis.ConnectionError("down")

    monkeypatch.setattr(task_status, "get_redis", lambda: DownRedis())
    task_status.record(NAME, "success")  # no exception


# ---------- /api/health/tasks ----------

NOW = datetime(2026, 12, 2, 12, 0, tzinfo=timezone.utc)


def seed(lock_redis, name, **fields):
    lock_redis.hashes[task_status.STATUS_PREFIX + name] = {k: v.isoformat() if isinstance(v, datetime) else v
                                                           for k, v in fields.items()}


def test_never_ran_is_unknown(lock_redis):
    health = task_health_service.get_tasks_health(NOW)
    assert health.status == "unknown"
    assert {t.task: (t.schedule_minutes, t.overdue) for t in health.tasks} == {
        "smartstock.run_inventory_check": (15, None),
        "smartstock.run_stockout_risk_check": (60, None),
        "smartstock.run_auto_recommendations": (None, None),
    }


def test_recent_successes_are_ok(lock_redis):
    seed(lock_redis, NAME, last_status="success", last_run_at=NOW - timedelta(minutes=5),
         last_success_at=NOW - timedelta(minutes=5))
    seed(lock_redis, "smartstock.run_stockout_risk_check", last_status="success",
         last_run_at=NOW - timedelta(minutes=50), last_success_at=NOW - timedelta(minutes=50))
    health = task_health_service.get_tasks_health(NOW)
    assert health.status == "ok"
    assert [t.overdue for t in health.tasks[:2]] == [False, False]


def test_stopped_worker_shows_as_overdue(lock_redis):
    # the 15-minute check last succeeded 31 minutes ago (> 2 intervals): worker or beat stopped
    seed(lock_redis, NAME, last_status="success", last_run_at=NOW - timedelta(minutes=31),
         last_success_at=NOW - timedelta(minutes=31))
    health = task_health_service.get_tasks_health(NOW)
    assert health.status == "degraded"
    assert health.tasks[0].overdue is True


def test_last_failure_is_degraded(lock_redis):
    seed(lock_redis, "smartstock.run_auto_recommendations", last_status="failure",
         last_run_at=NOW, last_failure_at=NOW, last_error="ValueError")
    health = task_health_service.get_tasks_health(NOW)
    assert health.status == "degraded"
    assert health.tasks[2].last_error == "ValueError"


def test_endpoint(client, lock_redis):
    seed(lock_redis, NAME, last_status="success", last_run_at=datetime.now(timezone.utc),
         last_success_at=datetime.now(timezone.utc))
    body = client.get("/api/health/tasks").json()
    assert body["status"] == "unknown"  # the hourly check has not run yet
    first = body["tasks"][0]
    assert (first["task"], first["last_status"], first["overdue"]) == (NAME, "success", False)


def test_endpoint_without_redis(client, monkeypatch):
    class DownRedis:
        def hgetall(self, name):
            raise redis.ConnectionError("down")

    monkeypatch.setattr(task_status, "get_redis", lambda: DownRedis())
    res = client.get("/api/health/tasks")
    assert res.status_code == 503
    assert res.json() == {"detail": {"status": "error", "redis": "unreachable"}}

from contextlib import nullcontext

from app.workers import inventory_tasks
from app.workers.locks import LOCK_PREFIX, single_run


def test_second_run_is_refused_while_the_first_holds_the_lock(lock_redis):
    with single_run("job", 600) as first:
        with single_run("job", 600) as second:
            assert (first, second) == (True, False)
        assert lock_redis.ttls[LOCK_PREFIX + "job"] == 600
    # released afterwards: the next run gets it
    with single_run("job", 600) as third:
        assert third is True
    assert lock_redis.values == {}


def test_locks_are_per_task(lock_redis):
    with single_run("inventory_check", 600) as a, single_run("stockout_risk_check", 600) as b:
        assert (a, b) == (True, True)


def test_lock_is_released_when_the_work_fails(lock_redis):
    try:
        with single_run("job", 600):
            raise RuntimeError("boom")
    except RuntimeError:
        pass
    assert lock_redis.values == {}


def test_expired_lock_taken_by_a_newer_run_is_not_deleted(lock_redis, caplog):
    with single_run("job", 600) as acquired:
        assert acquired
        # our lock expired and a newer run took it meanwhile
        lock_redis.values[LOCK_PREFIX + "job"] = "newer-run-token"
    assert lock_redis.values[LOCK_PREFIX + "job"] == "newer-run-token"
    assert "finished after its lock expired" in caplog.text


def test_tasks_skip_while_another_run_holds_their_lock(db, monkeypatch, lock_redis, queued_followups):
    monkeypatch.setattr(inventory_tasks, "SessionLocal", lambda: nullcontext(db))
    for task, name in [
        (inventory_tasks.run_inventory_check, "inventory_check"),
        (inventory_tasks.run_stockout_risk_check, "stockout_risk_check"),
        (inventory_tasks.run_auto_recommendations, "auto_recommendations"),
    ]:
        lock_redis.values[LOCK_PREFIX + name] = "another-run"
        assert task.apply().get() == inventory_tasks.SKIPPED == {"status": "skipped", "reason": "already_running"}
        del lock_redis.values[LOCK_PREFIX + name]
        assert task.apply().get() != inventory_tasks.SKIPPED  # runs normally once free
    # a skipped check queues no AI follow-up; the two real check runs queued one each
    assert queued_followups == ["auto", "auto"]


def test_lock_ttl_matches_the_hard_time_limit():
    assert inventory_tasks.LOCK_TTL_SECONDS == 600

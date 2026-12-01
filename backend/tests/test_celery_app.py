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

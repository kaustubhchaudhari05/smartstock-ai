import redis

from app.api.routes import health


class FakeRedis:
    def __init__(self, error: Exception | None = None):
        self.error = error

    def ping(self):
        if self.error:
            raise self.error
        return True


def test_health(client):
    body = client.get("/api/health").json()
    assert body["status"] == "ok" and body["app"] == "SmartStock AI"


def test_health_db(client):
    assert client.get("/api/health/db").json() == {"status": "ok", "database": "connected"}


def test_health_redis_connected(client, monkeypatch):
    monkeypatch.setattr(health, "get_redis", lambda: FakeRedis())
    res = client.get("/api/health/redis")
    assert res.status_code == 200
    assert res.json() == {"status": "ok", "redis": "connected"}


def test_health_redis_unreachable(client, monkeypatch, caplog):
    secret_url = "redis://:s3cret@redis:6379/0"
    monkeypatch.setattr(
        health, "get_redis", lambda: FakeRedis(redis.ConnectionError(f"Error connecting to {secret_url}"))
    )
    res = client.get("/api/health/redis")
    assert res.status_code == 503
    assert res.json() == {"detail": {"status": "error", "redis": "unreachable"}}
    assert "s3cret" not in caplog.text  # connection details are not logged

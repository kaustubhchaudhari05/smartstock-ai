"""Test fixtures.

Tests run against a separate database (<DATABASE_URL db name>_test, created on first use)
so the development data is never touched. Each test runs inside a transaction that is
rolled back afterwards; services may call commit(), which only releases a savepoint.
Fixtures commit() their data so a service-level rollback (e.g. after a rejected stock
movement) returns to the post-fixture state instead of discarding the fixtures.
"""

from collections.abc import Iterator
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import Base, get_db
from app.main import app
from app.models import Product, Supplier

DEV_URL = make_url(get_settings().database_url)
TEST_URL = DEV_URL.set(database=f"{DEV_URL.database}_test")


@pytest.fixture(scope="session")
def engine() -> Iterator[Engine]:
    admin = create_engine(DEV_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        exists = conn.scalar(
            text("SELECT 1 FROM pg_database WHERE datname = :name"), {"name": TEST_URL.database}
        )
        if not exists:
            conn.execute(text(f'CREATE DATABASE "{TEST_URL.database}"'))
    admin.dispose()

    test_engine = create_engine(TEST_URL)
    Base.metadata.drop_all(test_engine)
    Base.metadata.create_all(test_engine)
    yield test_engine
    test_engine.dispose()


@pytest.fixture
def db(engine: Engine) -> Iterator[Session]:
    connection = engine.connect()
    transaction = connection.begin()
    session = Session(bind=connection, join_transaction_mode="create_savepoint")
    try:
        yield session
    finally:
        session.close()
        transaction.rollback()
        connection.close()


@pytest.fixture(autouse=True)
def no_real_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    """Tests must never call a real LLM, even when the developer's .env has a working key.
    Tests that need one pass a FakeLLMClient or patch get_llm_client themselves."""
    from app.ai import recommendation_service
    from app.ai.client import LLMNotConfiguredError

    def refuse(*args, **kwargs):
        raise LLMNotConfiguredError("Tests must not call a real LLM")

    monkeypatch.setattr(recommendation_service, "get_llm_client", refuse)


class FakeLockRedis:
    """In-memory stand-in for the Redis calls used by app.workers.locks (SET NX EX, EVAL
    release) and app.workers.task_status (HSET / HGETALL)."""

    def __init__(self):
        self.values: dict[str, str] = {}
        self.ttls: dict[str, int] = {}
        self.hashes: dict[str, dict[str, str]] = {}

    def hset(self, name, mapping):
        self.hashes.setdefault(name, {}).update(mapping)

    def hgetall(self, name):
        return dict(self.hashes.get(name, {}))

    def set(self, key, value, nx=False, ex=None):
        if nx and key in self.values:
            return None
        self.values[key], self.ttls[key] = value, ex
        return True

    def eval(self, script, numkeys, key, token):
        if self.values.get(key) == token:
            del self.values[key]
            return 1
        return 0


@pytest.fixture(autouse=True)
def lock_redis(monkeypatch: pytest.MonkeyPatch) -> FakeLockRedis:
    """Task locks and task status use an in-memory Redis in tests (no Redis server needed)."""
    from app.workers import locks, task_status

    fake = FakeLockRedis()
    monkeypatch.setattr(locks, "get_redis", lambda: fake)
    monkeypatch.setattr(task_status, "get_redis", lambda: fake)
    return fake


@pytest.fixture(autouse=True)
def queued_followups(monkeypatch: pytest.MonkeyPatch) -> list[str]:
    """Tests must never send real Celery messages (the dev worker would run them).
    Captures the follow-up tasks that monitoring tasks queue."""
    from app.workers import inventory_tasks

    sent: list[str] = []
    monkeypatch.setattr(inventory_tasks.run_auto_recommendations, "delay", lambda *a, **k: sent.append("auto"))
    return sent


@pytest.fixture
def client(db: Session) -> Iterator[TestClient]:
    app.dependency_overrides[get_db] = lambda: db
    try:
        with TestClient(app) as test_client:
            yield test_client
    finally:
        app.dependency_overrides.clear()


@pytest.fixture
def supplier(db: Session) -> Supplier:
    s = Supplier(name="Acme Peripherals", email="orders@acme.example", lead_time_days=7)
    db.add(s)
    db.commit()
    return s


@pytest.fixture
def inactive_supplier(db: Session) -> Supplier:
    s = Supplier(name="Old Supplier", email="old@supplier.example", lead_time_days=3, is_active=False)
    db.add(s)
    db.commit()
    return s


@pytest.fixture
def product(db: Session, supplier: Supplier) -> Product:
    p = Product(
        sku="WM-001",
        name="Wireless Mouse",
        category="Electronics",
        current_stock=12,
        reorder_point=20,
        minimum_stock=10,
        reorder_quantity=100,
        unit_cost=Decimal("8.50"),
        supplier=supplier,
    )
    db.add(p)
    db.commit()
    return p

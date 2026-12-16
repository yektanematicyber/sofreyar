
import os

# Isolate unit tests from developer .env DATABASE_URL (e.g. postgresql+psycopg://)
os.environ["DATABASE_URL"] = "sqlite://"

import pytest

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.database import Base, get_db
from app.email_service import FakeEmailSender, get_email_sender
from app.main import app
from app import rate_limiter
from app.llm.factory import reset_llm_service

# Disable rate limiting for unit tests to prevent test client throttling
rate_limiter.RATE_LIMIT_ENABLED = False


@pytest.fixture(autouse=True)
def isolate_llm_mode_for_tests(monkeypatch):
    """Ensures automated tests run in deterministic fake/mocked mode even if .env has LLM_MODE=real."""
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("LLM_PROVIDER", "google")
    reset_llm_service()
    yield
    reset_llm_service()



@pytest.fixture
def test_engine():
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )

    @event.listens_for(engine, "connect")
    def _set_sqlite_pragma(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    Base.metadata.create_all(bind=engine)

    yield engine

    Base.metadata.drop_all(bind=engine)
    engine.dispose()


@pytest.fixture
def db_session(test_engine):
    TestingSessionLocal = sessionmaker(
        bind=test_engine,
        autoflush=False,
        autocommit=False,
    )

    db = TestingSessionLocal()

    try:
        yield db
    finally:
        db.close()


@pytest.fixture
def fake_email_sender():
    return FakeEmailSender()


@pytest.fixture
def client(test_engine, fake_email_sender):
    TestingSessionLocal = sessionmaker(
        bind=test_engine,
        autoflush=False,
        autocommit=False,
    )

    def override_get_db():
        db = TestingSessionLocal()
        try:
            yield db
        finally:
            db.close()

    app.dependency_overrides[get_db] = override_get_db
    app.dependency_overrides[get_email_sender] = lambda: fake_email_sender

    # عمداً از with استفاده نمی‌کنیم تا lifespan اجرا نشود.
    test_client = TestClient(app)

    yield test_client

    app.dependency_overrides.clear()

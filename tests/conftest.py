import os
from urllib.parse import urlparse, urlunsplit

import pytest
from dotenv import load_dotenv
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

load_dotenv()


def _resolve_test_db_url() -> str:
    explicit = os.getenv("TEST_DATABASE_URL", "").strip()
    if explicit:
        return explicit

    base_url = os.getenv("DATABASE_URL", "").strip()
    if not base_url or not base_url.startswith(("postgresql://", "postgresql+")):
        raise RuntimeError(
            "PostgreSQL DATABASE_URL or TEST_DATABASE_URL must be configured for tests."
        )
    parsed = urlparse(base_url)
    return urlunsplit(("postgresql", parsed.netloc, "/safreyar_test", parsed.query, ""))


TEST_DB_URL = _resolve_test_db_url()
os.environ["TEST_DATABASE_URL"] = TEST_DB_URL
os.environ["DATABASE_URL"] = TEST_DB_URL

from scripts.setup_test_db import ensure_test_database  # noqa: E402

ensure_test_database()

from app import rate_limiter  # noqa: E402
from app.database import Base, get_db  # noqa: E402
from app.email_service import FakeEmailSender, get_email_sender  # noqa: E402
from app.llm.factory import reset_llm_service  # noqa: E402
from app.main import app  # noqa: E402

# Disable rate limiting by default for unit tests; dedicated tests re-enable it explicitly
rate_limiter.RATE_LIMIT_ENABLED = False


@pytest.fixture(autouse=True)
def isolate_llm_mode_for_tests(monkeypatch):
    """Ensures automated tests run in deterministic fake/mocked mode even if .env has LLM_MODE=real."""
    monkeypatch.setenv("LLM_MODE", "fake")
    monkeypatch.setenv("LLM_PROVIDER", "google")
    reset_llm_service()
    yield
    reset_llm_service()


@pytest.fixture(scope="session")
def pg_test_engine():
    engine = create_engine(TEST_DB_URL, pool_pre_ping=True)
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    yield engine
    Base.metadata.drop_all(bind=engine)
    engine.dispose()


def _truncate_all_tables(engine) -> None:
    table_names = [f'"{t.name}"' for t in reversed(Base.metadata.sorted_tables)]
    if not table_names:
        return
    with engine.begin() as conn:
        conn.execute(text(f"TRUNCATE TABLE {', '.join(table_names)} RESTART IDENTITY CASCADE"))


@pytest.fixture
def test_engine(pg_test_engine):
    _truncate_all_tables(pg_test_engine)
    yield pg_test_engine
    _truncate_all_tables(pg_test_engine)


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

    # Intentionally not using `with TestClient(app)` so startup lifespan does not run per test.
    test_client = TestClient(app)

    yield test_client

    app.dependency_overrides.clear()

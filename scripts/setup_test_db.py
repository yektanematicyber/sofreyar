"""Creates the dedicated PostgreSQL test database (safreyar_test) if missing."""

import os
from urllib.parse import urlparse, urlunsplit

import psycopg2
from dotenv import load_dotenv

load_dotenv()


def resolve_test_database_url() -> str:
    explicit = os.getenv("TEST_DATABASE_URL", "").strip()
    if explicit:
        return explicit

    base_url = os.getenv("DATABASE_URL", "").strip()
    if not base_url:
        raise RuntimeError("DATABASE_URL or TEST_DATABASE_URL must be set.")

    parsed = urlparse(base_url)
    scheme = "postgresql" if parsed.scheme.startswith("postgresql") else parsed.scheme
    netloc = parsed.netloc
    return urlunsplit((scheme, netloc, "/safreyar_test", parsed.query, ""))


def ensure_test_database() -> str:
    test_url = resolve_test_database_url()
    parsed = urlparse(test_url)
    target_db = parsed.path.lstrip("/")
    if not target_db or not target_db.endswith("_test"):
        raise RuntimeError(
            f"Refusing to manage non-test database '{target_db}'. Name must end with '_test'."
        )

    admin_conn = psycopg2.connect(
        host=parsed.hostname or "localhost",
        port=parsed.port or 5432,
        user=parsed.username or "postgres",
        password=parsed.password or "",
        dbname="postgres",
    )
    admin_conn.autocommit = True
    try:
        with admin_conn.cursor() as cur:
            cur.execute("SELECT 1 FROM pg_database WHERE datname = %s", (target_db,))
            exists = cur.fetchone() is not None
            if not exists:
                cur.execute(f'CREATE DATABASE "{target_db}"')
                print(f"Created PostgreSQL test database: {target_db}")
            else:
                print(f"PostgreSQL test database already exists: {target_db}")
    finally:
        admin_conn.close()

    return test_url


if __name__ == "__main__":
    ensure_test_database()

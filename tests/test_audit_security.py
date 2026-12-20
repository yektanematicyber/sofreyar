from io import BytesIO
from unittest.mock import patch

from app.models import Ingredient, PantryItem


def _register(client, email: str, password: str = "AuditPass123") -> tuple[dict[str, str], int]:
    res = client.post(
        "/auth/register",
        json={"name": "Audit User", "email": email, "password": password},
    )
    assert res.status_code == 201
    body = res.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["id"]


def test_bug001_scan_expiry_bounded_read_and_safe_error_codes(client, db_session):
    headers, user_id = _register(client, "bug001@example.com")
    ing = Ingredient(name="شیر تازه", category="لبنیات", default_unit="l")
    db_session.add(ing)
    db_session.commit()
    db_session.refresh(ing)

    item = PantryItem(user_id=user_id, ingredient_id=ing.id, quantity=1.0, unit="l")
    db_session.add(item)
    db_session.commit()
    db_session.refresh(item)

    # 1. Invalid MIME type must include standardized error_code
    bad_mime = client.post(
        f"/pantry/{item.id}/scan-expiry",
        headers=headers,
        files={"image": ("note.txt", BytesIO(b"hello"), "text/plain")},
    )
    assert bad_mime.status_code == 400
    assert bad_mime.json().get("error_code") == "INVALID_REQUEST"

    # 2. Oversized upload (>5MB) returns 413 with PAYLOAD_TOO_LARGE
    huge = client.post(
        f"/pantry/{item.id}/scan-expiry",
        headers=headers,
        files={"image": ("big.jpg", BytesIO(b"x" * (5 * 1024 * 1024 + 10)), "image/jpeg")},
    )
    assert huge.status_code == 413
    assert huge.json().get("error_code") == "PAYLOAD_TOO_LARGE"

    # 3. Corrupted image bytes (ValueError in OCR) must return 400 INVALID_REQUEST, NOT unhandled 500
    with patch("app.routers.pantry.extract_expiry_date", side_effect=ValueError("Invalid image file")):
        corrupt = client.post(
            f"/pantry/{item.id}/scan-expiry",
            headers=headers,
            files={"image": ("broken.jpg", BytesIO(b"not-a-real-jpeg"), "image/jpeg")},
        )
    assert corrupt.status_code == 400
    assert corrupt.json().get("error_code") == "INVALID_REQUEST"


def test_bug002_auth_401_and_ip_rate_limit_429_include_error_code(client):
    from app import rate_limiter
    from app.routers.auth import login_rate_limiter

    # 1. Missing / invalid auth token -> 401 with error_code="UNAUTHORIZED"
    no_auth = client.get("/users/me")
    assert no_auth.status_code == 401
    assert no_auth.json().get("error_code") == "UNAUTHORIZED"

    bad_auth = client.get("/users/me", headers={"Authorization": "Bearer not-a-jwt"})
    assert bad_auth.status_code == 401
    assert bad_auth.json().get("error_code") == "UNAUTHORIZED"

    # 2. IP rate limiter -> 429 with error_code="RATE_LIMIT_EXCEEDED" and Retry-After
    rate_limiter.RATE_LIMIT_ENABLED = True
    login_rate_limiter.requests.clear()
    try:
        for _ in range(5):
            client.post("/auth/login", json={"email": "nobody@example.com", "password": "x"})
        blocked = client.post("/auth/login", json={"email": "nobody@example.com", "password": "x"})
        assert blocked.status_code == 429
        assert blocked.json().get("error_code") == "RATE_LIMIT_EXCEEDED"
        assert "Retry-After" in blocked.headers
    finally:
        rate_limiter.RATE_LIMIT_ENABLED = False
        login_rate_limiter.requests.clear()


def test_bug003_spoofed_x_forwarded_for_cannot_bypass_rate_limit(client):
    from app import rate_limiter
    from app.routers.auth import login_rate_limiter

    rate_limiter.RATE_LIMIT_ENABLED = True
    login_rate_limiter.requests.clear()
    try:
        # Attacker rotates X-Forwarded-For on every request from same socket peer
        for i in range(5):
            res = client.post(
                "/auth/login",
                headers={"X-Forwarded-For": f"203.0.113.{i + 1}"},
                json={"email": "victim@example.com", "password": "wrong"},
            )
            assert res.status_code == 401

        # 6th attempt with yet another spoofed X-Forwarded-For MUST still be blocked with 429
        blocked = client.post(
            "/auth/login",
            headers={"X-Forwarded-For": "203.0.113.99"},
            json={"email": "victim@example.com", "password": "wrong"},
        )
        assert blocked.status_code == 429
        assert blocked.json()["error_code"] == "RATE_LIMIT_EXCEEDED"
    finally:
        rate_limiter.RATE_LIMIT_ENABLED = False
        login_rate_limiter.requests.clear()


def test_bug004_concurrent_reset_password_only_allows_one_claim(client, fake_email_sender):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    from fastapi.testclient import TestClient
    from app.main import app

    _register(client, "bug004@example.com")
    forgot = client.post("/auth/forgot-password", json={"email": "bug004@example.com"})
    assert forgot.status_code == 200
    raw_token = fake_email_sender.sent_messages[-1]["token"]

    barrier = threading.Barrier(2)

    def _attempt_reset(new_pw: str) -> int:
        local_client = TestClient(app)
        barrier.wait()
        resp = local_client.post(
            "/auth/reset-password",
            json={"token": raw_token, "new_password": new_pw},
        )
        return resp.status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        f1 = pool.submit(_attempt_reset, "ConcurrentPassOne123")
        f2 = pool.submit(_attempt_reset, "ConcurrentPassTwo123")
        statuses = sorted([f1.result(), f2.result()])

    # Exactly ONE concurrent request may succeed (200); the other MUST fail with 400!
    assert statuses == [200, 400]

from datetime import timedelta

from sqlalchemy import select

import app.rate_limiter
from app.auth import hash_reset_token
from app.models import PasswordResetToken
from app.models.pantry_item import utc_now_naive
from app.routers.auth import forgot_rate_limiter, forgot_username_rate_limiter, reset_rate_limiter


def test_forgot_password_identical_response_and_hashed_storage(client, db_session, fake_email_sender):
    client.post(
        "/auth/register",
        json={
            "name": "Recovery User",
            "email": "exists@example.com",
            "password": "StrongPassword123",
            "username": "rec_user",
        },
    )

    res_exists = client.post("/auth/forgot-password", json={"email": "exists@example.com"})
    res_missing = client.post("/auth/forgot-password", json={"email": "nobody@example.com"})

    assert res_exists.status_code == 200
    assert res_missing.status_code == 200
    assert res_exists.json() == res_missing.json()
    assert "reset_token" not in res_exists.json()

    assert len(fake_email_sender.sent_messages) == 1
    raw_token = fake_email_sender.sent_messages[0]["token"]
    assert raw_token not in res_exists.text

    stored = db_session.scalar(select(PasswordResetToken))
    assert stored is not None
    assert stored.token_hash != raw_token
    assert stored.token_hash == hash_reset_token(raw_token)


def test_reset_password_expired_token_rejected(client, db_session, fake_email_sender):
    client.post(
        "/auth/register",
        json={"name": "Expired User", "email": "expired@example.com", "password": "OldPassword123"},
    )
    client.post("/auth/forgot-password", json={"email": "expired@example.com"})
    raw_token = fake_email_sender.sent_messages[-1]["token"]

    record = db_session.scalar(
        select(PasswordResetToken).where(PasswordResetToken.token_hash == hash_reset_token(raw_token))
    )
    assert record is not None
    record.expires_at = utc_now_naive() - timedelta(minutes=1)
    db_session.commit()

    res = client.post(
        "/auth/reset-password",
        json={"token": raw_token, "new_password": "BrandNewPassword123"},
    )
    assert res.status_code == 400
    assert res.json()["error_code"] == "INVALID_RESET_TOKEN"


def test_reset_password_revokes_existing_sessions(client, fake_email_sender):
    client.post(
        "/auth/register",
        json={"name": "Session User", "email": "sess@example.com", "password": "OldPassword123"},
    )
    old_token = client.post(
        "/auth/login",
        json={"email": "sess@example.com", "password": "OldPassword123"},
    ).json()["access_token"]
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 200

    client.post("/auth/forgot-password", json={"email": "sess@example.com"})
    raw_reset = fake_email_sender.sent_messages[-1]["token"]

    res = client.post(
        "/auth/reset-password",
        json={"token": raw_reset, "new_password": "NewPassword123"},
    )
    assert res.status_code == 200

    # Existing JWT issued before reset MUST now be rejected
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {old_token}"}).status_code == 401


def test_forgot_username_generic_response_and_no_leak(client, fake_email_sender):
    client.post(
        "/auth/register",
        json={
            "name": "ID User",
            "email": "iduser@example.com",
            "password": "StrongPassword123",
            "username": "ali_chef.1",
        },
    )

    res_exists = client.post("/auth/forgot-username", json={"email": "iduser@example.com"})
    res_missing = client.post("/auth/forgot-username", json={"email": "missing@example.com"})

    assert res_exists.status_code == 200
    assert res_missing.status_code == 200
    assert res_exists.json() == res_missing.json()
    assert "ali_chef.1" not in res_exists.text

    assert len(fake_email_sender.sent_messages) == 1
    assert fake_email_sender.sent_messages[0]["kind"] == "username_reminder"
    assert fake_email_sender.sent_messages[0]["username"] == "ali_chef.1"


def test_logout_revokes_only_current_token(client):
    client.post(
        "/auth/register",
        json={"name": "Logout User", "email": "logout@example.com", "password": "StrongPassword123"},
    )
    tok1 = client.post(
        "/auth/login",
        json={"email": "logout@example.com", "password": "StrongPassword123"},
    ).json()["access_token"]
    tok2 = client.post(
        "/auth/login",
        json={"email": "logout@example.com", "password": "StrongPassword123"},
    ).json()["access_token"]

    logout_res = client.post("/auth/logout", headers={"Authorization": f"Bearer {tok1}"})
    assert logout_res.status_code == 200

    # Revoked token is rejected, while the second session remains valid
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {tok1}"}).status_code == 401
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {tok2}"}).status_code == 200


def test_recovery_rate_limit_per_email_across_different_ips(client):
    app.rate_limiter.RATE_LIMIT_ENABLED = True
    app.rate_limiter.TRUST_PROXY_HEADERS = True
    forgot_rate_limiter.requests.clear()
    forgot_username_rate_limiter.requests.clear()
    reset_rate_limiter.requests.clear()
    try:
        # 3 requests from 3 DIFFERENT IPs targeting the SAME email -> 4th must be blocked
        for idx in range(3):
            res = client.post(
                "/auth/forgot-password",
                json={"email": "same_target@example.com"},
                headers={"X-Forwarded-For": f"10.0.0.{idx + 1}"},
            )
            assert res.status_code == 200

        blocked = client.post(
            "/auth/forgot-password",
            json={"email": "same_target@example.com"},
            headers={"X-Forwarded-For": "10.0.0.99"},
        )
        assert blocked.status_code == 429
    finally:
        app.rate_limiter.RATE_LIMIT_ENABLED = False
        app.rate_limiter.TRUST_PROXY_HEADERS = False
        forgot_rate_limiter.requests.clear()
        forgot_username_rate_limiter.requests.clear()
        reset_rate_limiter.requests.clear()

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


def test_bug005_huge_and_non_finite_quantities_rejected_with_422(client):
    headers, _ = _register(client, "bug005@example.com")

    # Huge quantity exceeding Numeric(10, 2) must return 422 INVALID_REQUEST, never 500 DATABASE_ERROR
    huge_shop = client.post(
        "/shopping-list",
        headers=headers,
        json={"name": "برنج", "quantity": 1e20, "unit": "kg"},
    )
    assert huge_shop.status_code == 422
    assert huge_shop.json()["error_code"] == "INVALID_REQUEST"

    # Huge / absurd quantity in pantry must also return 422
    huge_pantry = client.post(
        "/pantry",
        headers=headers,
        json={"name": "برنج", "quantity": 1e20, "unit": "kg"},
    )
    assert huge_pantry.status_code == 422
    assert huge_pantry.json()["error_code"] == "INVALID_REQUEST"

    # String "Infinity" must be rejected with 422, never stored as float('inf')
    inf_pantry = client.post(
        "/pantry",
        headers=headers,
        json={"name": "شیر", "quantity": "Infinity", "unit": "l"},
    )
    assert inf_pantry.status_code == 422
    assert inf_pantry.json()["error_code"] == "INVALID_REQUEST"


def test_idor_every_id_route_returns_404_for_other_user(client, db_session):
    """Verifies strict cross-user 404 isolation across all 14 routes accepting an object ID."""
    from datetime import date
    from app.models import Notification

    headers_owner, owner_id = _register(client, "idor_owner@example.com")
    headers_attacker, _ = _register(client, "idor_attacker@example.com")

    # Seed owner resources across pantry, recipes, shopping list, notifications, allergies, saved recipes, meal plans
    pantry_res = client.post(
        "/pantry",
        headers=headers_owner,
        json={"name": "تخم‌مرغ", "quantity": 6, "unit": "piece"},
    )
    assert pantry_res.status_code == 201
    pantry_id = pantry_res.json()["id"]

    sug_res = client.post(
        "/suggestions",
        headers=headers_owner,
        json={"meal_type": "breakfast", "servings": 2},
    )
    assert sug_res.status_code == 200
    recipe_id = sug_res.json()[0]["id"]

    shop_res = client.post(
        "/shopping-list",
        headers=headers_owner,
        json={"name": "شیر", "quantity": 1, "unit": "l"},
    )
    assert shop_res.status_code == 201
    shopping_id = shop_res.json()["id"]

    allergy_res = client.post(
        "/users/me/allergies",
        headers=headers_owner,
        json={"ingredient_name": "بادام زمینی"},
    )
    assert allergy_res.status_code == 201
    allergy_id = allergy_res.json()["id"]

    saved_res = client.post(
        "/users/me/saved-recipes",
        headers=headers_owner,
        json={"recipe_id": recipe_id},
    )
    assert saved_res.status_code == 201

    notif = Notification(
        user_id=owner_id,
        title="هشدار انقضا",
        message="تخم‌مرغ فردا منقضی می‌شود",
        notification_type="expiry_1_day",
        item_ids=[pantry_id],
        reference_date=date.today(),
        is_read=False,
    )
    db_session.add(notif)
    db_session.commit()
    db_session.refresh(notif)
    notif_id = notif.id

    client.put(
        "/health/profile",
        headers=headers_owner,
        json={
            "height_cm": 175.0,
            "weight_kg": 70.0,
            "activity_level": "moderate",
            "goal": "maintain",
        },
    )
    mp_res = client.post("/health/meal-plan", headers=headers_owner, json={"days": 2})
    assert mp_res.status_code == 201
    plan_id = mp_res.json()["id"]

    # Every single route taking an ID MUST return 404 when accessed by attacker
    checks = [
        ("PATCH /pantry/{id}", client.patch(f"/pantry/{pantry_id}", headers=headers_attacker, json={"quantity": 1})),
        ("DELETE /pantry/{id}", client.delete(f"/pantry/{pantry_id}", headers=headers_attacker)),
        (
            "POST /pantry/{id}/scan-expiry",
            client.post(
                f"/pantry/{pantry_id}/scan-expiry",
                headers=headers_attacker,
                files={"image": ("a.jpg", BytesIO(b"123"), "image/jpeg")},
            ),
        ),
        (
            "POST /suggestions pantry_item_ids",
            client.post("/suggestions", headers=headers_attacker, json={"pantry_item_ids": [pantry_id]}),
        ),
        ("GET /recipes/{id}", client.get(f"/recipes/{recipe_id}", headers=headers_attacker)),
        ("GET /recipes/{id}/pdf", client.get(f"/recipes/{recipe_id}/pdf", headers=headers_attacker)),
        (
            "POST /shopping-list/from-recipe",
            client.post("/shopping-list/from-recipe", headers=headers_attacker, json={"recipe_id": recipe_id}),
        ),
        (
            "PATCH /shopping-list/{id}",
            client.patch(f"/shopping-list/{shopping_id}", headers=headers_attacker, json={"is_checked": True}),
        ),
        ("DELETE /shopping-list/{id}", client.delete(f"/shopping-list/{shopping_id}", headers=headers_attacker)),
        ("PATCH /notifications/{id}/read", client.patch(f"/notifications/{notif_id}/read", headers=headers_attacker)),
        ("DELETE /users/me/allergies/{id}", client.delete(f"/users/me/allergies/{allergy_id}", headers=headers_attacker)),
        (
            "POST /users/me/saved-recipes",
            client.post("/users/me/saved-recipes", headers=headers_attacker, json={"recipe_id": recipe_id}),
        ),
        (
            "DELETE /users/me/saved-recipes/{id}",
            client.delete(f"/users/me/saved-recipes/{recipe_id}", headers=headers_attacker),
        ),
        ("GET /health/meal-plans/{id}", client.get(f"/health/meal-plans/{plan_id}", headers=headers_attacker)),
    ]

    for label, response in checks:
        assert response.status_code == 404, f"{label} returned {response.status_code} instead of 404"
        assert "error_code" in response.json(), f"{label} missing error_code"


def test_password_hash_never_exposed_and_unicode_double_submit_safe(client):
    headers, _ = _register(client, "unicode_sec@example.com")

    for path in ("/auth/me", "/users/me"):
        res = client.get(path, headers=headers)
        assert res.status_code == 200
        raw = res.text
        assert "hashed_password" not in raw
        assert "$2b$" not in raw

    # Double-submit allergy with Arabic yeh & ZWNJ variation -> clean 409 ALLERGY_EXISTS, never 500
    a1 = client.post("/users/me/allergies", headers=headers, json={"ingredient_name": "تخم‌مرغ"})
    assert a1.status_code == 201
    a2 = client.post("/users/me/allergies", headers=headers, json={"ingredient_name": "تخم   مرغ"})
    assert a2.status_code == 409
    assert a2.json()["error_code"] == "ALLERGY_EXISTS"

    # Double-submit shopping item with Arabic kaf & spaces -> clean 409 SHOPPING_ITEM_EXISTS
    s1 = client.post("/shopping-list", headers=headers, json={"name": "کلم سفید"})
    assert s1.status_code == 201
    s2 = client.post("/shopping-list", headers=headers, json={"name": "كلم   سفيد"})
    assert s2.status_code == 409
    assert s2.json()["error_code"] == "SHOPPING_ITEM_EXISTS"

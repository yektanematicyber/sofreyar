from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app import rate_limiter
from app.llm.interface import LLMInvalidResponse, LLMProviderError, LLMTimeout
from app.models import MealPlan, UserHealthProfile
from app.schemas.health import HEALTH_MEAL_PLAN_DISCLAIMER
from app.services.health_service import calculate_bmi


def _register_and_headers(client, email: str, password: str = "HealthPass123") -> tuple[dict[str, str], int]:
    res = client.post(
        "/auth/register",
        json={"name": "کاربر سلامت", "email": email, "password": password},
    )
    assert res.status_code == 201
    body = res.json()
    return {"Authorization": f"Bearer {body['access_token']}"}, body["id"]


def _valid_profile_payload(**overrides) -> dict:
    base = {
        "gender": "male",
        "birth_year": 1995,
        "height_cm": 175.0,
        "weight_kg": 70.0,
        "activity_level": "moderate",
        "goal": "maintain",
    }
    base.update(overrides)
    return base


# ==============================================================================
# 1. Health Check Compatibility & Profile CRUD / Validation (400)
# ==============================================================================


def test_root_health_check_still_works(client):
    res = client.get("/health")
    assert res.status_code == 200
    assert res.json() == {"status": "ok"}


def test_health_profile_missing_returns_404(client):
    headers, _ = _register_and_headers(client, "no_profile@example.com")

    res = client.get("/health/profile", headers=headers)
    assert res.status_code == 404
    assert res.json()["error_code"] == "HEALTH_PROFILE_MISSING"


def test_health_profile_upsert_and_read(client):
    headers, user_id = _register_and_headers(client, "profile_crud@example.com")

    put1 = client.put("/health/profile", headers=headers, json=_valid_profile_payload())
    assert put1.status_code == 200
    body1 = put1.json()
    assert body1["user_id"] == user_id
    assert body1["height_cm"] == 175.0
    assert body1["weight_kg"] == 70.0
    assert body1["activity_level"] == "moderate"
    assert body1["goal"] == "maintain"

    # Update profile
    put2 = client.put(
        "/health/profile",
        headers=headers,
        json=_valid_profile_payload(gender=None, birth_year=None, weight_kg=68.5, goal="lose"),
    )
    assert put2.status_code == 200
    body2 = put2.json()
    assert body2["gender"] is None
    assert body2["birth_year"] is None
    assert body2["weight_kg"] == 68.5
    assert body2["goal"] == "lose"

    get_res = client.get("/health/profile", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["weight_kg"] == 68.5


@pytest.mark.parametrize(
    "bad_override",
    [
        {"height_cm": 99.9},
        {"height_cm": 250.1},
        {"weight_kg": 29.9},
        {"weight_kg": 300.1},
        {"birth_year": 1850},
        {"birth_year": 2999},
        {"gender": "unknown"},
        {"activity_level": "extreme"},
        {"goal": "bulk"},
    ],
)
def test_health_profile_invalid_ranges_return_400(client, bad_override):
    headers, _ = _register_and_headers(client, "bad_profile@example.com")
    res = client.put(
        "/health/profile",
        headers=headers,
        json=_valid_profile_payload(**bad_override),
    )
    assert res.status_code == 400
    assert res.json()["error_code"] == "INVALID_REQUEST"


# ==============================================================================
# 2. Deterministic BMI Formula & Exact Boundary Tests (18.5, 25.0, 30.0)
# ==============================================================================


@pytest.mark.parametrize(
    ("height_cm", "weight_kg", "expected_bmi", "expected_category"),
    [
        # Using height_cm=100 (height_m=1.0) gives exact BMI == weight_kg for clean boundary checks
        (100.0, 18.4, 18.4, "underweight"),
        (100.0, 18.5, 18.5, "normal"),
        (100.0, 24.9, 24.9, "normal"),
        (100.0, 25.0, 25.0, "overweight"),
        (100.0, 29.9, 29.9, "overweight"),
        (100.0, 30.0, 30.0, "obese"),
        # Realistic height=200cm (height_m=2.0 -> height_m^2 = 4.0)
        (200.0, 74.0, 18.5, "normal"),
        (200.0, 100.0, 25.0, "overweight"),
        (200.0, 120.0, 30.0, "obese"),
    ],
)
def test_bmi_formula_and_exact_category_boundaries(height_cm, weight_kg, expected_bmi, expected_category):
    result = calculate_bmi(height_cm=height_cm, weight_kg=weight_kg)
    assert result.bmi == expected_bmi
    assert result.category == expected_category


def test_bmi_endpoint_and_healthy_weight_range(client):
    headers, _ = _register_and_headers(client, "bmi_user@example.com")

    # Missing profile -> 404 HEALTH_PROFILE_MISSING
    missing = client.get("/health/bmi", headers=headers)
    assert missing.status_code == 404
    assert missing.json()["error_code"] == "HEALTH_PROFILE_MISSING"

    # Set height=170cm, weight=65kg -> BMI = 65 / 2.89 = 22.5 (normal)
    # Healthy range: 18.5*2.89 = 53.5, 24.9*2.89 = 72.0
    put = client.put(
        "/health/profile",
        headers=headers,
        json=_valid_profile_payload(height_cm=170.0, weight_kg=65.0),
    )
    assert put.status_code == 200

    res = client.get("/health/bmi", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["bmi"] == 22.5
    assert body["category"] == "normal"
    assert body["healthy_weight_range_kg"] == {"min": 53.5, "max": 72.0}


# ==============================================================================
# 3. Meal Plan Generation, Allergies, Disclaimer, Rate Limiting, Isolation
# ==============================================================================


def test_meal_plan_missing_profile_returns_404(client):
    headers, _ = _register_and_headers(client, "mp_no_profile@example.com")
    res = client.post("/health/meal-plan", headers=headers, json={"days": 3})
    assert res.status_code == 404
    assert res.json()["error_code"] == "HEALTH_PROFILE_MISSING"


def test_meal_plan_generation_respects_allergies_persists_and_includes_disclaimer(client):
    headers, _ = _register_and_headers(client, "mp_full@example.com")

    client.put(
        "/health/profile",
        headers=headers,
        json=_valid_profile_payload(goal="lose"),
    )
    # Add allergies
    a1 = client.post("/users/me/allergies", headers=headers, json={"ingredient_name": "تخم‌مرغ"})
    a2 = client.post("/users/me/allergies", headers=headers, json={"ingredient_name": "ماست"})
    assert a1.status_code == 201
    assert a2.status_code == 201

    res = client.post("/health/meal-plan", headers=headers, json={"days": 3})
    assert res.status_code == 201
    body = res.json()
    assert body["id"] > 0
    assert body["goal"] == "lose"
    assert body["disclaimer"] == HEALTH_MEAL_PLAN_DISCLAIMER
    assert len(body["days"]) == 3
    for day in body["days"]:
        for meal in day["meals"]:
            joined = meal["title"] + " " + " ".join(meal["items"])
            assert "تخم" not in joined
            assert "ماست" not in joined

    # List and single GET preserve disclaimer and ownership
    list_res = client.get("/health/meal-plans", headers=headers)
    assert list_res.status_code == 200
    assert len(list_res.json()) == 1
    assert list_res.json()[0]["id"] == body["id"]
    assert list_res.json()[0]["disclaimer"] == HEALTH_MEAL_PLAN_DISCLAIMER

    get_res = client.get(f"/health/meal-plans/{body['id']}", headers=headers)
    assert get_res.status_code == 200
    assert get_res.json()["id"] == body["id"]
    assert get_res.json()["disclaimer"] == HEALTH_MEAL_PLAN_DISCLAIMER


def test_meal_plan_ownership_isolation_returns_404(client):
    headers_a, _ = _register_and_headers(client, "mp_owner@example.com")
    headers_b, _ = _register_and_headers(client, "mp_other@example.com")

    client.put("/health/profile", headers=headers_a, json=_valid_profile_payload())
    created = client.post("/health/meal-plan", headers=headers_a, json={"days": 2})
    assert created.status_code == 201
    plan_id = created.json()["id"]

    # User B cannot list or read User A's meal plan
    list_b = client.get("/health/meal-plans", headers=headers_b)
    assert list_b.status_code == 200
    assert list_b.json() == []

    get_b = client.get(f"/health/meal-plans/{plan_id}", headers=headers_b)
    assert get_b.status_code == 404
    assert get_b.json()["error_code"] == "MEAL_PLAN_NOT_FOUND"


def test_meal_plan_rate_limit_enforced_per_user(client):
    from app.rate_limiter import meal_plan_rate_limiter

    assert meal_plan_rate_limiter.times == 3
    assert meal_plan_rate_limiter.seconds == 86400

    headers, _ = _register_and_headers(client, "mp_rl@example.com")
    client.put("/health/profile", headers=headers, json=_valid_profile_payload())

    rate_limiter.RATE_LIMIT_ENABLED = True
    meal_plan_rate_limiter.requests.clear()
    try:
        for _ in range(3):
            ok = client.post("/health/meal-plan", headers=headers, json={"days": 1})
            assert ok.status_code == 201

        blocked = client.post("/health/meal-plan", headers=headers, json={"days": 1})
        assert blocked.status_code == 429
        assert blocked.json()["error_code"] == "RATE_LIMIT_EXCEEDED"
        assert "Retry-After" in blocked.headers
    finally:
        rate_limiter.RATE_LIMIT_ENABLED = False
        meal_plan_rate_limiter.requests.clear()


def test_meal_plan_llm_error_mappings(client, monkeypatch):
    headers, _ = _register_and_headers(client, "mp_errs@example.com")
    client.put("/health/profile", headers=headers, json=_valid_profile_payload())

    for exc, expected_status, expected_code in [
        (LLMTimeout("timeout"), 504, "LLM_TIMEOUT"),
        (LLMInvalidResponse("bad json"), 502, "INVALID_LLM_RESPONSE"),
        (LLMProviderError("provider down"), 502, "LLM_PROVIDER_ERROR"),
    ]:
        mock_llm = AsyncMock()
        mock_llm.generate_meal_plan.side_effect = exc
        monkeypatch.setattr("app.routers.health.get_llm_service", lambda m=mock_llm: m)

        res = client.post("/health/meal-plan", headers=headers, json={"days": 2})
        assert res.status_code == expected_status
        assert res.json()["error_code"] == expected_code


def test_delete_account_cascades_health_profile_and_meal_plans(client, db_session):
    headers, user_id = _register_and_headers(client, "mp_cascade@example.com", password="DeleteMe123")
    client.put("/health/profile", headers=headers, json=_valid_profile_payload())
    mp = client.post("/health/meal-plan", headers=headers, json={"days": 2})
    assert mp.status_code == 201

    del_res = client.request(
        "DELETE",
        "/users/me",
        headers=headers,
        json={"password": "DeleteMe123"},
    )
    assert del_res.status_code == 204

    db_session.expire_all()
    assert db_session.get(UserHealthProfile, user_id) is None
    assert (
        db_session.scalars(select(MealPlan).where(MealPlan.user_id == user_id)).all()
        == []
    )

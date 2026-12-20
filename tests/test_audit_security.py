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

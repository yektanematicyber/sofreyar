from datetime import date, timedelta

from app.models import Ingredient, PantryItem
from app.services.notification_service import generate_expiry_notifications


def create_user_and_headers(client, email: str) -> tuple[dict[str, str], int]:
    reg = client.post(
        "/auth/register",
        json={"name": "Notif User", "email": email, "password": "TestPassword123"},
    )
    user_id = reg.json()["id"]
    login = client.post(
        "/auth/login",
        json={"email": email, "password": "TestPassword123"},
    )
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user_id


def add_pantry_item(
    db_session,
    user_id: int,
    name: str,
    expiry_date: date | None,
) -> PantryItem:
    ing = Ingredient(name=name, category="لبنیات", default_unit="piece")
    db_session.add(ing)
    db_session.flush()
    item = PantryItem(
        user_id=user_id,
        ingredient_id=ing.id,
        quantity=1.0,
        unit="piece",
        expiry_date=expiry_date,
    )
    db_session.add(item)
    db_session.commit()
    db_session.refresh(item)
    return item


def test_notifications_require_authentication(client):
    assert client.get("/notifications").status_code == 401
    assert client.post("/notifications/read-all").status_code == 401
    assert client.patch("/notifications/1/read").status_code == 401


def test_generate_expiry_notifications_grouped_and_idempotent(client, db_session):
    headers, user_id = create_user_and_headers(client, "notif1@example.com")
    today = date(2026, 12, 12)

    milk = add_pantry_item(db_session, user_id, "شیر", today + timedelta(days=1))
    yogurt = add_pantry_item(db_session, user_id, "ماست", today + timedelta(days=1))
    cheese = add_pantry_item(db_session, user_id, "پنیر", today + timedelta(days=2))
    # Outside 2-day window & expired -> ignored
    add_pantry_item(db_session, user_id, "برنج", today + timedelta(days=10))
    add_pantry_item(db_session, user_id, "خامه", today - timedelta(days=1))

    created = generate_expiry_notifications(db_session, reference_date=today)
    assert created == 2

    # Second run on same day must be idempotent (0 new notifications)
    created_again = generate_expiry_notifications(db_session, reference_date=today)
    assert created_again == 0

    res = client.get("/notifications", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["unread_count"] == 2
    assert len(body["items"]) == 2

    by_type = {n["notification_type"]: n for n in body["items"]}
    assert set(by_type.keys()) == {"expiry_1_day", "expiry_2_days"}
    assert by_type["expiry_1_day"]["item_ids"] == [milk.id, yogurt.id]
    assert "شیر" in by_type["expiry_1_day"]["message"]
    assert "ماست" in by_type["expiry_1_day"]["message"]
    assert by_type["expiry_2_days"]["item_ids"] == [cheese.id]


def test_mark_read_unread_only_and_user_isolation(client, db_session):
    headers1, user1_id = create_user_and_headers(client, "notif_owner@example.com")
    headers2, _ = create_user_and_headers(client, "notif_other@example.com")
    today = date(2026, 12, 12)

    add_pantry_item(db_session, user1_id, "تخم مرغ", today)
    add_pantry_item(db_session, user1_id, "نان", today + timedelta(days=1))
    assert generate_expiry_notifications(db_session, reference_date=today) == 2

    items = client.get("/notifications", headers=headers1).json()["items"]
    first_id = items[0]["id"]

    # Another user cannot read or mark owner's notifications
    assert client.get("/notifications", headers=headers2).json() == {
        "unread_count": 0,
        "items": [],
    }
    other_patch = client.patch(f"/notifications/{first_id}/read", headers=headers2)
    assert other_patch.status_code == 404
    assert other_patch.json()["error_code"] == "NOTIFICATION_NOT_FOUND"

    # Mark one read
    mark_one = client.patch(f"/notifications/{first_id}/read", headers=headers1)
    assert mark_one.status_code == 200
    assert mark_one.json()["is_read"] is True

    unread = client.get("/notifications?unread_only=true", headers=headers1).json()
    assert unread["unread_count"] == 1
    assert len(unread["items"]) == 1

    # Mark all read
    mark_all = client.post("/notifications/read-all", headers=headers1)
    assert mark_all.status_code == 200
    assert mark_all.json() == {"updated": 1}

    after = client.get("/notifications?unread_only=true", headers=headers1).json()
    assert after["unread_count"] == 0
    assert after["items"] == []

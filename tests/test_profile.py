from sqlalchemy import select

from app.models import Ingredient, PantryItem, Recipe, SavedRecipe, UserAllergy


def register_and_login(client, email: str, name: str = "Profile User", password: str = "StrongPass123", username: str | None = None):
    payload = {"name": name, "email": email, "password": password}
    if username is not None:
        payload["username"] = username
    reg = client.post("/auth/register", json=payload)
    assert reg.status_code == 201, reg.text
    tok = client.post("/auth/login", json={"email": email, "password": password}).json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}, reg.json()["id"]


def test_profile_get_patch_name_and_never_returns_password_hash(client):
    headers, _ = register_and_login(client, "prof1@example.com", name="سارا احمدی")

    me = client.get("/users/me", headers=headers)
    assert me.status_code == 200
    body = me.json()
    assert body["name"] == "سارا احمدی"
    assert body["email"] == "prof1@example.com"
    assert body["username"] is None
    assert "created_at" in body
    assert "hashed_password" not in body
    assert "password" not in body

    patched = client.patch("/users/me", headers=headers, json={"name": "سارا رضایی"})
    assert patched.status_code == 200
    assert patched.json()["name"] == "سارا رضایی"

    # Extra fields (like username/email) are forbidden on PATCH /users/me
    bad_extra = client.patch("/users/me", headers=headers, json={"name": "سارا", "username": "sara_r"})
    assert bad_extra.status_code == 422


def test_username_update_validation_and_case_insensitive_conflict(client):
    h1, _ = register_and_login(client, "u1@example.com")
    h2, _ = register_and_login(client, "u2@example.com")

    # Invalid usernames rejected
    for bad in ["ab", "UpperCase", "has space", "bad-dash", "a" * 21]:
        assert client.patch("/users/me/username", headers=h1, json={"username": bad}).status_code == 422

    ok = client.patch("/users/me/username", headers=h1, json={"username": "chef_ali.99"})
    assert ok.status_code == 200
    assert ok.json()["username"] == "chef_ali.99"

    # Conflict for another user -> 409 USERNAME_TAKEN
    conflict = client.patch("/users/me/username", headers=h2, json={"username": "chef_ali.99"})
    assert conflict.status_code == 409
    assert conflict.json()["error_code"] == "USERNAME_TAKEN"


def test_change_password_and_session_invalidation(client):
    headers, _ = register_and_login(client, "pwchange@example.com")

    wrong = client.post(
        "/users/me/password",
        headers=headers,
        json={"current_password": "WrongPassword!", "new_password": "NewValidPass123"},
    )
    assert wrong.status_code == 400
    assert wrong.json()["error_code"] == "INVALID_CREDENTIALS"

    ok = client.post(
        "/users/me/password",
        headers=headers,
        json={"current_password": "StrongPass123", "new_password": "NewValidPass123"},
    )
    assert ok.status_code == 200

    # Old JWT must be invalidated
    assert client.get("/users/me", headers=headers).status_code == 401
    # Login with new password succeeds
    new_login = client.post("/auth/login", json={"email": "pwchange@example.com", "password": "NewValidPass123"})
    assert new_login.status_code == 200


def test_delete_account_requires_password_and_cascades(client, db_session):
    headers, user_id = register_and_login(client, "delme@example.com")
    ing = Ingredient(name="تخم‌مرغ", category="پروتئین", default_unit="piece")
    db_session.add(ing)
    db_session.flush()
    db_session.add(PantryItem(user_id=user_id, ingredient_id=ing.id, quantity=4.0, unit="piece"))
    recipe = Recipe(
        user_id=user_id,
        title="املت ساده",
        summary="خلاصه تست",
        emoji="🍳",
        cooking_time=15,
        difficulty="easy",
        servings=2,
        ingredients=[{"name": "تخم‌مرغ", "amount": 2.0, "unit": "piece", "in_pantry": True}],
        uses=["تخم‌مرغ"],
        missing=[],
        steps=["مرحله ۱", "مرحله ۲", "مرحله ۳", "مرحله ۴", "مرحله ۵"],
        nutrition={"calories": 200, "protein_g": 12.0, "fiber_g": 1.0, "carbs_g": 2.0, "fat_g": 14.0},
    )
    db_session.add(recipe)
    db_session.commit()

    client.post("/users/me/allergies", headers=headers, json={"ingredient_name": "بادام زمینی"})
    client.post("/users/me/saved-recipes", headers=headers, json={"recipe_id": recipe.id})

    # Wrong password rejected
    bad_del = client.request("DELETE", "/users/me", headers=headers, json={"password": "WrongPassword"})
    assert bad_del.status_code == 400
    assert bad_del.json()["error_code"] == "INVALID_CREDENTIALS"

    # Correct password deletes user and cascades
    ok_del = client.request("DELETE", "/users/me", headers=headers, json={"password": "StrongPass123"})
    assert ok_del.status_code == 204

    # Token for deleted user rejected
    assert client.get("/users/me", headers=headers).status_code == 401
    assert db_session.scalars(select(PantryItem).where(PantryItem.user_id == user_id)).all() == []
    assert db_session.scalars(select(Recipe).where(Recipe.user_id == user_id)).all() == []
    assert db_session.scalars(select(UserAllergy).where(UserAllergy.user_id == user_id)).all() == []
    assert db_session.scalars(select(SavedRecipe).where(SavedRecipe.user_id == user_id)).all() == []


def test_allergies_normalization_double_submit_and_idor(client):
    h1, _ = register_and_login(client, "allergy1@example.com")
    h2, _ = register_and_login(client, "allergy2@example.com")

    c1 = client.post("/users/me/allergies", headers=h1, json={"ingredient_name": "بادام\u200cزميني"})
    assert c1.status_code == 201
    allergy_id = c1.json()["id"]
    assert c1.json()["ingredient_name"] == "بادام زمینی"

    # Duplicate / ZWNJ variant -> clean 409 ALLERGY_EXISTS, no duplicate row
    dup = client.post("/users/me/allergies", headers=h1, json={"ingredient_name": "  بادام   زمینی "})
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "ALLERGY_EXISTS"

    # Cross-user IDOR blocked with 404
    idor = client.delete(f"/users/me/allergies/{allergy_id}", headers=h2)
    assert idor.status_code == 404
    assert idor.json()["error_code"] == "ALLERGY_NOT_FOUND"

    # Owner delete works
    assert client.delete(f"/users/me/allergies/{allergy_id}", headers=h1).status_code == 204
    assert client.get("/users/me/allergies", headers=h1).json() == []


def test_saved_recipes_ownership_double_submit_and_delete(client, db_session):
    h1, u1 = register_and_login(client, "saver1@example.com")
    h2, _ = register_and_login(client, "saver2@example.com")

    recipe = Recipe(
        user_id=u1,
        title="کوکو سبزی",
        summary="کوکو سبزی خوشمزه",
        emoji="🌿",
        cooking_time=30,
        difficulty="easy",
        servings=2,
        ingredients=[{"name": "تخم‌مرغ", "amount": 3.0, "unit": "piece", "in_pantry": True}],
        uses=["تخم‌مرغ"],
        missing=[],
        steps=["۱", "۲", "۳", "۴", "۵"],
        nutrition={"calories": 250, "protein_g": 14.0, "fiber_g": 3.0, "carbs_g": 6.0, "fat_g": 16.0},
    )
    db_session.add(recipe)
    db_session.commit()

    # User 2 cannot save User 1's recipe -> 404
    other_save = client.post("/users/me/saved-recipes", headers=h2, json={"recipe_id": recipe.id})
    assert other_save.status_code == 404
    assert other_save.json()["error_code"] == "RECIPE_NOT_FOUND"

    # Owner saves recipe
    ok_save = client.post("/users/me/saved-recipes", headers=h1, json={"recipe_id": recipe.id})
    assert ok_save.status_code == 201
    assert ok_save.json()["recipe_id"] == recipe.id
    assert ok_save.json()["recipe"]["title"] == "کوکو سبزی"

    # Double submit -> 409 SAVED_RECIPE_EXISTS
    dup = client.post("/users/me/saved-recipes", headers=h1, json={"recipe_id": recipe.id})
    assert dup.status_code == 409
    assert dup.json()["error_code"] == "SAVED_RECIPE_EXISTS"

    # List returns 1 for owner, 0 for other user
    assert len(client.get("/users/me/saved-recipes", headers=h1).json()) == 1
    assert client.get("/users/me/saved-recipes", headers=h2).json() == []

    # Cross-user delete -> 404
    assert client.delete(f"/users/me/saved-recipes/{recipe.id}", headers=h2).status_code == 404
    # Owner delete -> 204
    assert client.delete(f"/users/me/saved-recipes/{recipe.id}", headers=h1).status_code == 204


def test_notification_preferences_defaults_and_validation(client):
    headers, _ = register_and_login(client, "npref@example.com")

    default_res = client.get("/users/me/notification-preferences", headers=headers)
    assert default_res.status_code == 200
    assert default_res.json()["expiry_alert_enabled"] is True
    assert default_res.json()["days_before_expiry"] == 3

    # Out of range rejected
    assert client.patch("/users/me/notification-preferences", headers=headers, json={"days_before_expiry": 0}).status_code == 422
    assert client.patch("/users/me/notification-preferences", headers=headers, json={"days_before_expiry": 8}).status_code == 422

    updated = client.patch(
        "/users/me/notification-preferences",
        headers=headers,
        json={"expiry_alert_enabled": False, "days_before_expiry": 5},
    )
    assert updated.status_code == 200
    assert updated.json()["expiry_alert_enabled"] is False
    assert updated.json()["days_before_expiry"] == 5

    fetched = client.get("/users/me/notification-preferences", headers=headers)
    assert fetched.json()["expiry_alert_enabled"] is False
    assert fetched.json()["days_before_expiry"] == 5

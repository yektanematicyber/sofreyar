from app.models import Recipe, ShoppingItem
from app.services.shopping_service import normalize_shopping_name


def create_user_and_headers(client, email: str, name: str = "Test User") -> tuple[dict[str, str], int]:
    reg = client.post(
        "/auth/register",
        json={"name": name, "email": email, "password": "TestPassword123"},
    )
    user_id = reg.json()["id"]
    login = client.post(
        "/auth/login",
        json={"email": email, "password": "TestPassword123"},
    )
    token = login.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}, user_id


def seed_recipe(db_session, user_id: int, missing: list[str] | None = None) -> Recipe:
    recipe = Recipe(
        user_id=user_id,
        title="املت گوجه فرنگی",
        summary="یک املت ساده و سریع ایرانی مناسب صبحانه یا شام.",
        emoji="🍳",
        cooking_time=15,
        difficulty="easy",
        servings=2,
        ingredients=[
            {"name": "تخم مرغ", "amount": 2.0, "unit": "piece", "in_pantry": True},
            {"name": "گوجه فرنگی", "amount": 2.0, "unit": "piece", "in_pantry": False},
            {"name": "روغن مایع", "amount": 20.0, "unit": "ml", "in_pantry": False},
        ],
        uses=["تخم مرغ"],
        missing=missing if missing is not None else ["گوجه فرنگی", "روغن مایع"],
        steps=[
            "گوجه را خرد کنید.",
            "روغن را در تابه داغ کنید.",
            "گوجه‌ها را تفت دهید.",
            "تخم مرغ را اضافه کنید.",
        ],
        nutrition={
            "calories": 210,
            "protein_g": 12.0,
            "fiber_g": 2.0,
            "carbs_g": 6.0,
            "fat_g": 15.0,
        },
    )
    db_session.add(recipe)
    db_session.commit()
    db_session.refresh(recipe)
    return recipe


def test_shopping_list_requires_authentication(client):
    assert client.get("/shopping-list").status_code == 401
    assert client.post("/shopping-list", json={"name": "نان"}).status_code == 401
    assert client.patch("/shopping-list/1", json={"is_checked": True}).status_code == 401
    assert client.delete("/shopping-list/1").status_code == 401
    assert client.delete("/shopping-list/checked").status_code == 401
    assert client.post("/shopping-list/from-recipe", json={"recipe_id": 1}).status_code == 401


def test_create_list_ordering_and_update_shopping_items(client):
    headers, _ = create_user_and_headers(client, "shop_crud@example.com")

    res1 = client.post(
        "/shopping-list",
        headers=headers,
        json={"name": "  شیر   کم‌چرب  ", "quantity": 2, "unit": "l"},
    )
    assert res1.status_code == 201
    item1 = res1.json()
    assert item1["name"] == "شیر کم‌چرب"
    assert item1["quantity"] == 2.0
    assert item1["unit"] == "l"
    assert item1["is_checked"] is False
    assert item1["source_recipe_id"] is None

    res2 = client.post(
        "/shopping-list",
        headers=headers,
        json={"name": "نان سنگک"},
    )
    assert res2.status_code == 201
    item2 = res2.json()
    assert item2["quantity"] is None
    assert item2["unit"] is None

    # Check item1 -> checked items must appear after unchecked items
    patch_res = client.patch(
        f"/shopping-list/{item1['id']}",
        headers=headers,
        json={"is_checked": True, "quantity": 3},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["is_checked"] is True
    assert patch_res.json()["quantity"] == 3.0
    assert patch_res.json()["unit"] == "l"

    all_items = client.get("/shopping-list", headers=headers).json()
    assert [i["id"] for i in all_items] == [item2["id"], item1["id"]]

    unchecked_only = client.get(
        "/shopping-list?include_checked=false", headers=headers
    ).json()
    assert [i["id"] for i in unchecked_only] == [item2["id"]]

    # Rename item2
    rename_res = client.patch(
        f"/shopping-list/{item2['id']}",
        headers=headers,
        json={"name": "نان بربری"},
    )
    assert rename_res.status_code == 200
    assert rename_res.json()["name"] == "نان بربری"


def test_quantity_unit_pairing_validation(client):
    headers, _ = create_user_and_headers(client, "shop_val@example.com")

    # Quantity without unit -> 422
    bad_create = client.post(
        "/shopping-list",
        headers=headers,
        json={"name": "سیب", "quantity": 2},
    )
    assert bad_create.status_code == 422
    assert bad_create.json()["error_code"] == "INVALID_REQUEST"

    # Unit without quantity -> 422
    bad_unit = client.post(
        "/shopping-list",
        headers=headers,
        json={"name": "سیب", "unit": "kg"},
    )
    assert bad_unit.status_code == 422

    # Create without quantity/unit, then patch only quantity -> 422
    created = client.post("/shopping-list", headers=headers, json={"name": "سیب"}).json()
    bad_patch = client.patch(
        f"/shopping-list/{created['id']}",
        headers=headers,
        json={"quantity": 1.5},
    )
    assert bad_patch.status_code == 422
    assert bad_patch.json()["error_code"] == "INVALID_REQUEST"


def test_normalization_and_duplicate_conflicts(client):
    headers, _ = create_user_and_headers(client, "shop_norm@example.com")

    # Verify helper directly
    assert normalize_shopping_name("گوجه فرنگی") == normalize_shopping_name("گوجه‌فرنگی")
    assert normalize_shopping_name("كيك   يزدي") == normalize_shopping_name("کیک یزدی")
    assert normalize_shopping_name("  Olive   Oil ") == normalize_shopping_name("olive oil")

    r1 = client.post("/shopping-list", headers=headers, json={"name": "گوجه فرنگی"})
    assert r1.status_code == 201

    # ZWNJ + extra spaces duplicate -> 409 SHOPPING_ITEM_EXISTS
    dup_zwnj = client.post("/shopping-list", headers=headers, json={"name": "  گوجه‌فرنگی  "})
    assert dup_zwnj.status_code == 409
    assert dup_zwnj.json()["error_code"] == "SHOPPING_ITEM_EXISTS"

    # Arabic Kaf/Yeh duplicate
    r2 = client.post("/shopping-list", headers=headers, json={"name": "کیک"})
    assert r2.status_code == 201
    dup_arabic = client.post("/shopping-list", headers=headers, json={"name": "كيك"})
    assert dup_arabic.status_code == 409
    assert dup_arabic.json()["error_code"] == "SHOPPING_ITEM_EXISTS"

    # Latin case duplicate
    r3 = client.post("/shopping-list", headers=headers, json={"name": "Tomato"})
    assert r3.status_code == 201
    dup_latin = client.post("/shopping-list", headers=headers, json={"name": "  tomato "})
    assert dup_latin.status_code == 409

    # Renaming an existing item to another existing item's normalized name -> 409
    rename_dup = client.patch(
        f"/shopping-list/{r2.json()['id']}",
        headers=headers,
        json={"name": "گوجه‌فرنگی"},
    )
    assert rename_dup.status_code == 409
    assert rename_dup.json()["error_code"] == "SHOPPING_ITEM_EXISTS"


def test_delete_single_and_delete_checked(client):
    headers, _ = create_user_and_headers(client, "shop_del@example.com")

    a = client.post("/shopping-list", headers=headers, json={"name": "پیاز"}).json()
    b = client.post("/shopping-list", headers=headers, json={"name": "سیر"}).json()
    c = client.post("/shopping-list", headers=headers, json={"name": "جعفری"}).json()

    client.patch(f"/shopping-list/{a['id']}", headers=headers, json={"is_checked": True})
    client.patch(f"/shopping-list/{b['id']}", headers=headers, json={"is_checked": True})

    del_checked = client.delete("/shopping-list/checked", headers=headers)
    assert del_checked.status_code == 200
    assert del_checked.json() == {"deleted": 2}

    remaining = client.get("/shopping-list", headers=headers).json()
    assert [i["id"] for i in remaining] == [c["id"]]

    del_one = client.delete(f"/shopping-list/{c['id']}", headers=headers)
    assert del_one.status_code == 204
    assert client.get("/shopping-list", headers=headers).json() == []


def test_from_recipe_adds_missing_skips_existing_and_checks_ownership(client, db_session):
    headers1, user1_id = create_user_and_headers(client, "shop_rec1@example.com")
    headers2, _ = create_user_and_headers(client, "shop_rec2@example.com")

    # User1 already has "گوجه‌فرنگی" (ZWNJ) in shopping list
    client.post("/shopping-list", headers=headers1, json={"name": "گوجه‌فرنگی"})

    recipe = seed_recipe(db_session, user1_id, missing=["گوجه فرنگی", "روغن مایع", "نمک"])

    res = client.post(
        "/shopping-list/from-recipe",
        headers=headers1,
        json={"recipe_id": recipe.id},
    )
    assert res.status_code == 200
    body = res.json()
    assert body["skipped"] == ["گوجه فرنگی"]
    assert [item["name"] for item in body["added"]] == ["روغن مایع", "نمک"]
    assert all(item["source_recipe_id"] == recipe.id for item in body["added"])

    # Another user trying to import user1's recipe -> 404 RECIPE_NOT_FOUND
    other_res = client.post(
        "/shopping-list/from-recipe",
        headers=headers2,
        json={"recipe_id": recipe.id},
    )
    assert other_res.status_code == 404
    assert other_res.json()["error_code"] == "RECIPE_NOT_FOUND"


def test_user_cannot_access_another_users_shopping_items(client):
    headers1, _ = create_user_and_headers(client, "owner_shop@example.com")
    headers2, _ = create_user_and_headers(client, "other_shop@example.com")

    created = client.post("/shopping-list", headers=headers1, json={"name": "برنج"}).json()
    item_id = created["id"]

    assert client.get("/shopping-list", headers=headers2).json() == []
    assert (
        client.patch(
            f"/shopping-list/{item_id}",
            headers=headers2,
            json={"is_checked": True},
        ).status_code
        == 404
    )
    assert client.delete(f"/shopping-list/{item_id}", headers=headers2).status_code == 404


def test_deleting_recipe_sets_source_recipe_id_to_null(client, db_session):
    headers, user_id = create_user_and_headers(client, "shop_fk@example.com")
    recipe = seed_recipe(db_session, user_id, missing=["روغن مایع"])

    res = client.post(
        "/shopping-list/from-recipe",
        headers=headers,
        json={"recipe_id": recipe.id},
    )
    assert res.status_code == 200
    item_id = res.json()["added"][0]["id"]
    assert res.json()["added"][0]["source_recipe_id"] == recipe.id

    db_session.delete(recipe)
    db_session.commit()

    db_session.expire_all()
    item = db_session.get(ShoppingItem, item_id)
    assert item is not None
    assert item.source_recipe_id is None


def test_shopping_list_and_recipe_pdf_exports(client, db_session, caplog):
    headers1, user1_id = create_user_and_headers(client, "shop_pdf1@example.com")
    headers2, _ = create_user_and_headers(client, "shop_pdf2@example.com")

    milk = client.post(
        "/shopping-list",
        headers=headers1,
        json={"name": "شیر", "quantity": 1, "unit": "l"},
    ).json()
    tomato = client.post(
        "/shopping-list",
        headers=headers1,
        json={"name": "گوجه فرنگی", "quantity": 2, "unit": "kg"},
    ).json()
    bread = client.post(
        "/shopping-list",
        headers=headers1,
        json={"name": "نان سنگک"},
    ).json()
    client.patch(
        f"/shopping-list/{tomato['id']}",
        headers=headers1,
        json={"is_checked": True},
    )

    # GET /shopping-list/pdf must reflect the exact items from GET /shopping-list
    list_items = client.get("/shopping-list", headers=headers1).json()
    assert len(list_items) == 3

    shop_pdf = client.get("/shopping-list/pdf", headers=headers1)
    assert shop_pdf.status_code == 200
    assert shop_pdf.headers["content-type"] == "application/pdf"
    assert "no-store" in shop_pdf.headers.get("cache-control", "")
    assert shop_pdf.content.startswith(b"%PDF-")
    assert "missing the following glyphs" not in caplog.text

    # Unchecked-only export must differ when checked items exist
    unchecked_pdf = client.get("/shopping-list/pdf?include_checked=false", headers=headers1)
    assert unchecked_pdf.status_code == 200
    assert unchecked_pdf.content != shop_pdf.content

    recipe = seed_recipe(db_session, user1_id)
    rec_pdf = client.get(f"/recipes/{recipe.id}/pdf", headers=headers1)
    assert rec_pdf.status_code == 200
    assert rec_pdf.headers["content-type"] == "application/pdf"
    assert rec_pdf.content.startswith(b"%PDF-")

    # Other user gets 404 on recipe PDF
    assert client.get(f"/recipes/{recipe.id}/pdf", headers=headers2).status_code == 404

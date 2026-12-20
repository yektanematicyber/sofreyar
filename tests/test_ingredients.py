from app.models import Ingredient


def test_search_ingredients(client, db_session):
    db_session.add(
        Ingredient(
            name="Test Tomato",
            category="Vegetable",
            default_unit="kg",
        )
    )
    db_session.commit()

    response = client.get("/ingredients/search?q=Tomato")

    assert response.status_code == 200
    assert len(response.json()) == 1
    assert response.json()[0]["name"] == "Test Tomato"


def test_search_ingredients_limit(client, db_session):
    db_session.add_all([
        Ingredient(name="Test Apple"),
        Ingredient(name="Test Apricot"),
        Ingredient(name="Test Avocado"),
    ])
    db_session.commit()

    response = client.get("/ingredients/search?q=Test&limit=2")

    assert response.status_code == 200
    assert len(response.json()) == 2


def test_search_ingredients_invalid_query(client):
    response = client.get("/ingredients/search?q=")

    assert response.status_code == 422


def test_search_ingredients_invalid_limit(client):
    response = client.get(
        "/ingredients/search?q=Tomato&limit=100"
    )

    assert response.status_code == 422


def test_ingredients_alias_and_persian_arabic_zwnj_normalization(client, db_session):
    db_session.add_all(
        [
            Ingredient(name="تخم‌مرغ", category="لبنیات", default_unit="عدد"),
            Ingredient(name="سیب‌زمینی", category="سبزیجات", default_unit="عدد"),
            Ingredient(name="گوجه فرنگی", category="سبزیجات", default_unit="عدد"),
            Ingredient(name="کلم", category="سبزیجات", default_unit="گرم"),
        ]
    )
    db_session.commit()

    # Alias GET /ingredients?q=... with space instead of ZWNJ
    res_zwnj = client.get("/ingredients", params={"q": "تخم   مرغ", "limit": 10})
    assert res_zwnj.status_code == 200
    assert [row["name"] for row in res_zwnj.json()] == ["تخم‌مرغ"]

    # Arabic yeh (ي) and space instead of ZWNJ
    res_arabic_yeh = client.get("/ingredients", params={"q": "سيب زميني"})
    assert res_arabic_yeh.status_code == 200
    assert [row["name"] for row in res_arabic_yeh.json()] == ["سیب‌زمینی"]

    # Arabic kaf (ك)
    res_arabic_kaf = client.get("/ingredients/search", params={"q": "كلم"})
    assert res_arabic_kaf.status_code == 200
    assert [row["name"] for row in res_arabic_kaf.json()] == ["کلم"]

    # LIKE wildcard should not dump everything
    res_wildcard = client.get("/ingredients", params={"q": "%"})
    assert res_wildcard.status_code == 200
    assert res_wildcard.json() == []

    # Whitespace-only query returns empty list safely
    res_spaces = client.get("/ingredients", params={"q": "   "})
    assert res_spaces.status_code == 200
    assert res_spaces.json() == []
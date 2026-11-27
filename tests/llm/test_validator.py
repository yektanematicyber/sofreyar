from datetime import date, timedelta

from app.llm.interface import Nutrition, PantryItemInput, Recipe, RecipeIngredient
from app.llm.validator import (
    canonicalize_ingredient,
    normalize_persian_text,
    validate_and_normalize_recipes,
    validate_meal_type_semantics,
)


def _make_recipe(
    title: str = "املت گوجه‌فرنگی",
    summary: str = "یک املت خوش‌رنگ و لذیذ با گوجه‌فرنگی تازه و تخم‌مرغ مناسب برای شروع روز.",
    time_minutes: int = 15,
    calories: int = 240,
    ingredients: list[RecipeIngredient] | None = None,
    uses: list[str] | None = None,
    missing: list[str] | None = None,
    steps: list[str] | None = None,
) -> Recipe:
    return Recipe(
        title=title,
        summary=summary,
        emoji="🍳",
        time_minutes=time_minutes,
        difficulty="easy",
        servings=2,
        ingredients=ingredients
        or [
            RecipeIngredient(name="تخم‌مرغ", amount=2.0, unit="piece", in_pantry=False),
            RecipeIngredient(name="گوجه‌فرنگی", amount=2.0, unit="piece", in_pantry=False),
        ],
        uses=uses if uses is not None else [],
        missing=missing if missing is not None else [],
        steps=steps
        or [
            "گوجه‌فرنگی‌ها را بشویید و به صورت نگینی بسیار ریز خرد کنید.",
            "گوجه‌ها را در تابه با حرارت متوسط ۵ دقیقه تفت دهید تا آبشان کشیده شود.",
            "روغن مایع و نمک را اضافه کرده و ۳ دقیقه تفت دهید تا سس غلیظ شود.",
            "تخم‌مرغ‌ها را شکسته و روی حرارت ملایم بپزید تا آماده سرو شود.",
        ],
        nutrition=Nutrition(
            calories=calories,
            protein_g=14.0,
            fiber_g=2.0,
            carbs_g=8.0,
            fat_g=15.0,
        ),
    )


def test_persian_normalization_and_synonyms():
    # ZWNJ and spacing variations
    assert canonicalize_ingredient("تخم‌مرغ") == canonicalize_ingredient("تخم مرغ")
    assert canonicalize_ingredient("تخممرغ") == canonicalize_ingredient("تخم‌مرغ")

    # Cultivar and alias variations
    assert canonicalize_ingredient("خیار بوته‌ای") == canonicalize_ingredient("خیار")
    assert canonicalize_ingredient("خیار بوتهای") == canonicalize_ingredient("خیار")
    assert canonicalize_ingredient("گوجه") == canonicalize_ingredient("گوجه‌فرنگی")
    assert canonicalize_ingredient("گوجه فرنگی تازه") == canonicalize_ingredient("گوجه")

    # Arabic Kaf / Yeh variants
    assert normalize_persian_text("كباب و شير") == "کباب و شیر"

    # Negative isolation: distinct foods must NEVER collapse together
    assert canonicalize_ingredient("شیر") != canonicalize_ingredient("ماست")
    assert canonicalize_ingredient("سیب") != canonicalize_ingredient("سیب‌زمینی")
    assert canonicalize_ingredient("رب گوجه") != canonicalize_ingredient("گوجه‌فرنگی")
    assert canonicalize_ingredient("خیارشور") != canonicalize_ingredient("خیار")


def test_validator_rejects_false_uses_and_recalculates_in_pantry():
    # User only has خیار بوته‌ای, NOT تخم‌مرغ and NOT زعفران
    pantry = [PantryItemInput(name="خیار بوته‌ای", quantity=3.0, unit="piece")]

    # LLM falsely claims it uses زعفران and تخم‌مرغ, and marks خیار as missing!
    deceptive_recipe = _make_recipe(
        title="تست پنیر و خیار صبحانه",
        summary="یک تست سبک و سالم همراه با خیار تازه و پنیر برای صبحانه‌ای سریع.",
        ingredients=[
            RecipeIngredient(name="تخم‌مرغ", amount=2.0, unit="piece", in_pantry=True),
            RecipeIngredient(name="زعفران", amount=1.0, unit="g", in_pantry=True),
            RecipeIngredient(name="خیار", amount=1.0, unit="piece", in_pantry=False),
        ],
        uses=["زعفران", "تخم‌مرغ"],
        missing=["خیار"],
    )

    result = validate_and_normalize_recipes([deceptive_recipe], pantry, meal_type="breakfast")
    assert len(result.valid_recipes) == 1
    fixed = result.valid_recipes[0]

    # Validator stripped false uses and recalculated trusted خیار match
    assert fixed.uses == ["خیار بوته‌ای"]
    assert "تخم‌مرغ" in fixed.missing
    assert "زعفران" in fixed.missing
    assert "خیار" not in fixed.missing

    ing_map = {ing.name: ing.in_pantry for ing in fixed.ingredients}
    assert ing_map["تخم‌مرغ"] is False
    assert ing_map["زعفران"] is False
    assert ing_map["خیار"] is True


def test_validator_rejects_recipe_with_zero_genuine_pantry_matches():
    pantry = [PantryItemInput(name="شیر", quantity=1.0, unit="l")]
    # LLM falsely lists ماست and عسل in uses (شیر != ماست)
    fake_match_recipe = _make_recipe(
        title="نان و پنیر و ماست",
        summary="صبحانه‌ای ساده با پنیر، ماست و نان تازه که طعمی دلچسب دارد.",
        ingredients=[
            RecipeIngredient(name="ماست", amount=200.0, unit="g", in_pantry=True),
            RecipeIngredient(name="نان سنگک", amount=1.0, unit="piece", in_pantry=False),
        ],
        uses=["ماست"],
    )

    result = validate_and_normalize_recipes([fake_match_recipe], pantry, meal_type="breakfast")
    assert len(result.valid_recipes) == 0
    assert len(result.rejection_reasons) == 1


def test_validator_detects_partial_quantity_shortage_and_unit_conversion():
    # Pantry has 2 eggs and 0.5 kg (= 500g) yogurt
    pantry = [
        PantryItemInput(name="تخم مرغ", quantity=2.0, unit="piece"),
        PantryItemInput(name="ماست", quantity=0.5, unit="kg"),
    ]
    recipe = _make_recipe(
        title="املت تخم‌مرغ و ماست",
        summary="یک صبحانه کامل و پروتئینی با تخم‌مرغ و ماست که سریع آماده می‌شود.",
        ingredients=[
            RecipeIngredient(name="تخم‌مرغ", amount=4.0, unit="piece", in_pantry=True),  # Partial shortage: needs 4, has 2
            RecipeIngredient(name="ماست", amount=300.0, unit="g", in_pantry=False),  # Full match: needs 300g, has 500g
        ],
    )

    result = validate_and_normalize_recipes([recipe], pantry, meal_type="breakfast")
    assert len(result.valid_recipes) == 1
    fixed = result.valid_recipes[0]

    ing_map = {ing.name: ing.in_pantry for ing in fixed.ingredients}
    # 0.5 kg >= 300 g -> True; 2 piece < 4 piece -> False (partial shortage)
    assert ing_map["ماست"] is True
    assert ing_map["تخم‌مرغ"] is False
    assert "تخم مرغ" in fixed.uses
    assert "ماست" in fixed.uses
    assert any("کسری 2 piece" in m for m in fixed.missing)


def test_semantic_meal_type_classifier_without_forbidden_keywords():
    # Generic title WITHOUT words like "پلو" or "خورشت", but ingredients are rice + chicken
    hidden_lunch_dish = _make_recipe(
        title="بشقاب ویژه سرآشپز",
        summary="یک ترکیب کامل و بسیار سیرکننده از سینه مرغ پخته‌شده همراه با برنج معطر.",
        time_minutes=45,
        calories=550,
        ingredients=[
            RecipeIngredient(name="سینه مرغ", amount=200.0, unit="g", in_pantry=True),
            RecipeIngredient(name="برنج طارم", amount=150.0, unit="g", in_pantry=True),
        ],
    )
    ok_breakfast, _ = validate_meal_type_semantics(hidden_lunch_dish, "breakfast")
    assert ok_breakfast is False

    ok_snack, _ = validate_meal_type_semantics(hidden_lunch_dish, "snack")
    assert ok_snack is False

    ok_lunch, _ = validate_meal_type_semantics(hidden_lunch_dish, "lunch")
    assert ok_lunch is True

    # Light beverage/sweet snack without main-meal protein/rice rejected for lunch
    light_drink = _make_recipe(
        title="نوشیدنی انرژی‌بخش صبحگاهی",
        summary="ترکیبی سریع و شیرین با موز، شیر و عسل برای انرژی فوری.",
        time_minutes=5,
        calories=190,
        ingredients=[
            RecipeIngredient(name="شیر", amount=200.0, unit="ml", in_pantry=True),
            RecipeIngredient(name="موز", amount=1.0, unit="piece", in_pantry=False),
            RecipeIngredient(name="عسل", amount=15.0, unit="g", in_pantry=False),
        ],
    )
    ok_for_lunch, _ = validate_meal_type_semantics(light_drink, "lunch")
    assert ok_for_lunch is False
    ok_for_snack, _ = validate_meal_type_semantics(light_drink, "snack")
    assert ok_for_snack is True


def test_validator_rejects_short_steps_and_expired_items():
    # Pantry item expired yesterday must not count as available
    yesterday = date.today() - timedelta(days=1)
    pantry = [PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece", expiry_date=yesterday)]

    recipe = _make_recipe(
        title="املت ساده",
        ingredients=[RecipeIngredient(name="تخم‌مرغ", amount=2.0, unit="piece", in_pantry=True)],
    )
    res_expired = validate_and_normalize_recipes([recipe], pantry, meal_type="breakfast")
    assert len(res_expired.valid_recipes) == 0

    # Fresh pantry, but recipe only has 2 steps
    fresh_pantry = [PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece")]
    brief_recipe = _make_recipe(
        title="املت کوتاه",
        steps=["تخم مرغ را بشکنید.", "بپزید."],
        ingredients=[RecipeIngredient(name="تخم‌مرغ", amount=2.0, unit="piece", in_pantry=True)],
    )
    res_brief = validate_and_normalize_recipes([brief_recipe], fresh_pantry, meal_type="breakfast")
    assert len(res_brief.valid_recipes) == 0

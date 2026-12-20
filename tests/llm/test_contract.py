import asyncio
from datetime import date
from app.llm.factory import get_llm_service
from app.llm.fake import FakeLLMService
from app.llm.interface import (
    LLMInvalidResponse,
    LLMTimeout,
    Nutrition,
    PantryItemInput,
    Recipe,
    RecipeIngredient,
)


def test_fake_llm_service_returns_four_recipes():
    service = FakeLLMService()
    pantry = [
        PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece", expiry_date=date(2026, 11, 20)),
        PantryItemInput(name="گوجه‌فرنگی", quantity=5.0, unit="piece"),
        PantryItemInput(name="برنج", quantity=1.0, unit="kg"),
    ]

    recipes = asyncio.run(
        service.generate_recipes(pantry_items=pantry, meal_type="lunch", servings=2)
    )

    assert isinstance(recipes, list)
    assert len(recipes) == 4

    for recipe in recipes:
        assert isinstance(recipe, Recipe)
        assert recipe.title
        assert recipe.summary
        assert recipe.emoji
        assert recipe.time_minutes > 0
        assert recipe.difficulty in ("easy", "medium", "hard")
        assert recipe.servings == 2
        assert len(recipe.ingredients) > 0
        assert len(recipe.steps) > 0
        assert isinstance(recipe.nutrition, Nutrition)
        assert recipe.nutrition.calories > 0
        assert isinstance(recipe.uses, list)
        assert isinstance(recipe.missing, list)

        # Check ingredients validation
        for ing in recipe.ingredients:
            assert isinstance(ing, RecipeIngredient)
            assert ing.name
            assert ing.amount > 0
            assert ing.unit
            assert isinstance(ing.in_pantry, bool)


def test_fake_llm_service_respects_meal_types_and_detailed_steps():
    service = FakeLLMService()

    # Breakfast with only eggs must NOT return rice/lunch dishes and every recipe must use eggs
    breakfast_recipes = asyncio.run(
        service.generate_recipes(
            pantry_items=[PantryItemInput(name="تخم‌مرغ", quantity=4.0, unit="piece")],
            meal_type="breakfast",
            servings=2,
        )
    )
    assert 1 <= len(breakfast_recipes) <= 4
    for r in breakfast_recipes:
        assert len(r.steps) >= 5
        assert len(r.uses) >= 1
        assert "تخم‌مرغ" in r.uses
        assert "پلو" not in r.title
        assert "چلو" not in r.title
        assert "زرشک" not in r.title

    # Snack with cucumber & yogurt
    snack_recipes = asyncio.run(
        service.generate_recipes(
            pantry_items=[
                PantryItemInput(name="ماست کم‌چرب", quantity=400.0, unit="g"),
                PantryItemInput(name="خیار بوته‌ای", quantity=2.0, unit="piece"),
            ],
            meal_type="snack",
            servings=2,
        )
    )
    assert 1 <= len(snack_recipes) <= 4
    for r in snack_recipes:
        assert len(r.steps) >= 5
        assert len(r.uses) >= 1


def test_fake_llm_service_single_ingredient_no_artificial_fillers():
    service = FakeLLMService()
    # "لوبیا" in dinner only has 1 real catalog dish ("خوراک لوبیا و قارچ گرم"), should return 1 without fake fillers
    recipes = asyncio.run(
        service.generate_recipes(
            pantry_items=[PantryItemInput(name="لوبیا چیتی", quantity=250.0, unit="g")],
            meal_type="dinner",
            servings=2,
        )
    )
    assert len(recipes) == 1
    assert recipes[0].uses == ["لوبیا چیتی"]
    assert len(recipes[0].steps) >= 5


def test_factory_returns_fake_by_default(monkeypatch):
    from app.llm.config import LLMConfig
    from app.llm.factory import reset_llm_service
    reset_llm_service()
    monkeypatch.delenv("LLM_MODE", raising=False)
    monkeypatch.setattr("app.llm.factory.get_llm_config", lambda: LLMConfig(_env_file=None))
    service = get_llm_service()
    assert isinstance(service, FakeLLMService)


def test_factory_returns_fake_explicit(monkeypatch):
    from app.llm.factory import reset_llm_service
    reset_llm_service()
    monkeypatch.setenv("LLM_MODE", "fake")
    service = get_llm_service()
    assert isinstance(service, FakeLLMService)


def test_factory_returns_real_when_configured(monkeypatch):
    from app.llm.factory import reset_llm_service
    reset_llm_service()
    monkeypatch.setenv("LLM_MODE", "real")
    monkeypatch.setenv("LLM_PROVIDER", "google")
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-key-12345")
    from app.llm.gemini_client import GeminiLLMService

    service = get_llm_service()
    assert isinstance(service, GeminiLLMService)
    reset_llm_service()


def test_interface_exceptions():
    assert issubclass(LLMTimeout, Exception)
    assert issubclass(LLMInvalidResponse, Exception)


def test_fake_llm_service_generate_meal_plan_respects_days_goal_and_allergies():
    from app.llm.interface import HealthProfileInput, MealPlanOutput

    service = FakeLLMService()
    profile = HealthProfileInput(
        gender="male",
        birth_year=1995,
        height_cm=178.0,
        weight_kg=78.0,
        activity_level="moderate",
        goal="lose",
    )
    plan = asyncio.run(
        service.generate_meal_plan(
            profile=profile,
            days=3,
            goal="lose",
            allergies=["تخم‌مرغ", "ماست"],
        )
    )
    assert isinstance(plan, MealPlanOutput)
    assert plan.goal == "lose"
    assert len(plan.days) == 3
    assert [d.day for d in plan.days] == [1, 2, 3]
    for day in plan.days:
        assert len(day.meals) == 4
        for meal in day.meals:
            joined = meal.title + " " + " ".join(meal.items)
            assert "تخم" not in joined
            assert "ماست" not in joined

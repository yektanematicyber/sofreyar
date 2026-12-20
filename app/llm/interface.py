from datetime import date
from typing import Literal, Protocol
from pydantic import BaseModel, Field

MealType = Literal["breakfast", "lunch", "dinner", "snack"]
HealthGoal = Literal["lose", "maintain", "gain"]
ActivityLevel = Literal["sedentary", "light", "moderate", "active"]
Gender = Literal["male", "female", "other"]
TARGET_RECIPE_COUNT = 4

class PantryItemInput(BaseModel):
    name: str
    quantity: float
    unit: str                     # g, kg, ml, l, piece
    expiry_date: date | None = None

class RecipeIngredient(BaseModel):
    name: str
    amount: float
    unit: str
    in_pantry: bool

class Nutrition(BaseModel):       # per serving, approximate
    calories: int
    protein_g: float
    fiber_g: float
    carbs_g: float
    fat_g: float

class Recipe(BaseModel):
    title: str
    summary: str
    emoji: str
    time_minutes: int = Field(gt=0)
    difficulty: Literal["easy", "medium", "hard"]
    servings: int = Field(gt=0)
    ingredients: list[RecipeIngredient]
    uses: list[str]               # pantry items the recipe uses
    missing: list[str]            # required items not in the pantry
    steps: list[str]
    nutrition: Nutrition


class HealthProfileInput(BaseModel):
    gender: Gender | None = None
    birth_year: int | None = None
    height_cm: float = Field(ge=100, le=250)
    weight_kg: float = Field(ge=30, le=300)
    activity_level: ActivityLevel
    goal: HealthGoal


class MealPlanMeal(BaseModel):
    meal_type: MealType
    title: str = Field(min_length=1)
    items: list[str] = Field(min_length=1)
    approx_calories: int = Field(gt=0)


class MealPlanDay(BaseModel):
    day: int = Field(ge=1, le=7)
    meals: list[MealPlanMeal] = Field(min_length=1)
    total_calories: int = Field(gt=0)


class MealPlanOutput(BaseModel):
    goal: HealthGoal
    daily_target_calories: int = Field(gt=0)
    days: list[MealPlanDay] = Field(min_length=1, max_length=7)
    notes: str | None = None


class LLMTimeout(Exception): ...
class LLMInvalidResponse(Exception): ...
class LLMProviderError(Exception): ...
class LLMInvalidRequestError(LLMProviderError): ...
class LLMAuthenticationError(LLMProviderError): ...
class LLMModelNotFoundError(LLMProviderError): ...
class LLMRateLimitError(LLMProviderError): ...

class LLMService(Protocol):
    async def generate_recipes(
        self, pantry_items: list[PantryItemInput],
        meal_type: MealType, servings: int,
    ) -> list[Recipe]: ...      # Validated recipes (4 recipes in real mode)

    async def generate_meal_plan(
        self,
        profile: HealthProfileInput,
        days: int,
        goal: HealthGoal,
        allergies: list[str],
        user_id: int | None = None,
        request_id: str | None = None,
    ) -> MealPlanOutput: ...

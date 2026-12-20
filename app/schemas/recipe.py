from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

MealType = Literal["breakfast", "lunch", "dinner", "snack"]


class SuggestionRequest(BaseModel):
    meal_type: MealType = Field(
        default="lunch",
        description="نوع وعده غذایی: breakfast, lunch, dinner, snack (پیش‌فرض: lunch)",
        examples=["lunch"],
    )
    servings: int = Field(
        default=2,
        ge=1,
        le=8,
        description="تعداد نفرات (بین ۱ تا ۸ نفر، پیش‌فرض: ۲)",
        examples=[2],
    )
    pantry_item_ids: list[int] | None = Field(
        default=None,
        description="فهرست اختیاری شناسه آیتم‌های انبار کاربر برای محدود کردن پیشنهاد به مواد انتخابی",
    )
    refresh: bool = Field(
        default=False,
        description="در صورت true بودن، کش نادیده گرفته شده و پیشنهادهای جدید تولید می‌شود",
    )
    exclude_titles: list[str] = Field(
        default_factory=list,
        max_length=30,
        description="عنوان غذاهایی که قبلاً نمایش داده شده‌اند تا در پیشنهاد جدید تکرار نشوند",
    )


class RecipeIngredientOut(BaseModel):
    name: str
    amount: float
    unit: str
    in_pantry: bool

    model_config = ConfigDict(from_attributes=True)


class NutritionOut(BaseModel):
    calories: int
    protein_g: float
    fiber_g: float
    carbs_g: float
    fat_g: float

    model_config = ConfigDict(from_attributes=True)


class RecipeOut(BaseModel):
    id: int
    user_id: int
    title: str
    summary: str
    emoji: str
    cooking_time: int = Field(description="زمان پخت به دقیقه")
    time_minutes: int | None = Field(default=None, description="نام جایگزین برای زمان پخت")
    difficulty: str
    servings: int
    ingredients: list[RecipeIngredientOut]
    uses: list[str]
    missing: list[str]
    steps: list[str]
    nutrition: NutritionOut
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)

    def model_post_init(self, __context):
        if self.time_minutes is None:
            self.time_minutes = self.cooking_time


class ErrorResponse(BaseModel):
    detail: str
    error_code: str
